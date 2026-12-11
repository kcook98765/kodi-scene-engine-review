// SPDX-License-Identifier: GPL-2.0-or-later
#include "session.hpp"

#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <charconv>
#include <cmath>
#include <locale>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <utility>

namespace kse
{
namespace
{
using Clock = std::chrono::steady_clock;
constexpr std::size_t MaxCommandBytes = 4096;
constexpr unsigned MaxBatch = 32, MaxSlots = 16;
constexpr std::size_t MaxPixels = 4 * 1024 * 1024;

void Require(bool condition, const char* message)
{
  if (!condition)
    throw std::runtime_error(message);
}

class File
{
public:
  explicit File(int fd) : m_fd(fd) {}
  ~File() { if (m_fd >= 0) close(m_fd); }
  File(const File&) = delete;
  File& operator=(const File&) = delete;
  int Get() const { return m_fd; }
  int Take() { return std::exchange(m_fd, -1); }
private:
  int m_fd;
};

struct stat PrivateFile(int fd, bool directory, bool replaced = false)
{
  struct stat info{};
  Require(fd >= 0 && fstat(fd, &info) == 0 && info.st_uid == geteuid() &&
          (info.st_mode & (S_IRWXG | S_IRWXO)) == 0 &&
          (directory ? S_ISDIR(info.st_mode) : S_ISREG(info.st_mode) &&
           (info.st_nlink == 1 || (replaced && info.st_nlink == 0))),
          "session path is not a private owned file or directory");
  return info;
}

bool SessionId(std::string_view id)
{
  return id.size() == 32 && std::all_of(id.begin(), id.end(), [](char c) {
    return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f');
  });
}

std::string_view Take(std::string_view& text, char delimiter)
{
  const auto offset = text.find(delimiter);
  if (offset == std::string_view::npos)
    return std::exchange(text, {});
  const auto token = text.substr(0, offset);
  text.remove_prefix(offset + 1);
  return token;
}

template<typename Number>
Number Parse(std::string_view token, Number minimum, Number maximum)
{
  Number value{};
  Require(!token.empty() && token.size() <= 24, "invalid command number");
  auto [end, error] = std::from_chars(token.data(), token.data() + token.size(), value);
  Require(error == std::errc{} && end == token.data() + token.size() &&
            value >= minimum && value <= maximum, "invalid command number");
  return value;
}

struct Change
{
  std::size_t object = 0;
  std::optional<Vec3> offset;
  float yaw = 0;
  std::optional<std::uint32_t> tag;
  std::optional<Image> texture;
};
}

Session::~Session()
{
  Close();
}

Scene Session::Open(std::string_view profile, std::string_view launch)
{
  Close();
  while (profile.ends_with('/'))
    profile.remove_suffix(1);
  Require(profile.starts_with('/') && profile.size() <= 3072 && profile.find('\0') == std::string_view::npos,
          "invalid active Kodi profile path");
  const std::string rootPath = std::string(profile) + "/sessions/";
  Require(launch.starts_with(rootPath), "scene is outside the private session root");
  launch.remove_prefix(rootPath.size());
  Require(launch.size() == 42 && launch.substr(32) == "/scene.kse" &&
          SessionId(launch.substr(0, 32)), "invalid session launch path");
  File profileDir(open(std::string(profile).c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW));
  Require(profileDir.Get() >= 0, "missing Kodi game profile");
  File root(openat(profileDir.Get(), "sessions", O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW));
  PrivateFile(root.Get(), true);
  File owner(openat(root.Get(), "owner.lock", O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK));
  PrivateFile(owner.Get(), false);
  Require(flock(owner.Get(), LOCK_SH | LOCK_NB) == -1 && errno == EWOULDBLOCK,
          "no Python owner holds the profile lease");
  const auto id = std::string(launch.substr(0, 32));
  File directory(openat(root.Get(), id.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW));
  PrivateFile(directory.Get(), true);
  File launcher(openat(directory.Get(), "launcher.lock", O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK));
  PrivateFile(launcher.Get(), false);
  Require(flock(launcher.Get(), LOCK_SH | LOCK_NB) == -1 && errno == EWOULDBLOCK,
          "no Python owner holds this session lease");
  File lease(openat(directory.Get(), "engine.lock",
                   O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK, 0600));
  PrivateFile(lease.Get(), false);
  Require(flock(lease.Get(), LOCK_EX | LOCK_NB) == 0, "session has already been claimed");
  m_directory = directory.Take();
  m_lease = lease.Take();
  m_launcher = launcher.Take();
  m_ack = m_event = 0;
  m_generation = 1;
  m_pose = {};
  m_nextPose = {};
  m_wire.clear();
  m_status = "ok";
  m_events = {};
  try
  {
    return LoadScene(Read("scene.kse", MaxSceneBytes));
  }
  catch (...)
  {
    Close("load-failed");
    throw;
  }
}

void Session::Ready()
{
  m_idle = {};
  m_lastFrame = Clock::now();
  m_nextPoll = m_lastFrame;
  Publish("ready");
}

void Session::Close(std::string_view reason) noexcept
{
  if (!IsOpen())
    return;
  try { Publish(reason); } catch (...) {}
  close(std::exchange(m_launcher, -1));
  close(std::exchange(m_lease, -1));
  close(std::exchange(m_directory, -1));
}

std::vector<std::uint8_t> Session::Read(const char* name, std::size_t limit, bool missingOk)
{
  File file(openat(m_directory, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK));
  if (missingOk && file.Get() < 0 && errno == ENOENT)
    return {};
  // After replacement a concurrently opened command remains an immutable snapshot.
  const auto info = PrivateFile(file.Get(), false, std::string_view(name) == "command");
  Require(info.st_size > 0 && static_cast<std::uint64_t>(info.st_size) <= limit,
          "session file exceeds length limits");
  std::vector<std::uint8_t> bytes(static_cast<std::size_t>(info.st_size));
  for (std::size_t offset = 0; offset < bytes.size();)
  {
    const auto count = read(file.Get(), bytes.data() + offset, bytes.size() - offset);
    if (count < 0 && errno == EINTR)
      continue;
    Require(count > 0, "session file changed during read");
    offset += static_cast<std::size_t>(count);
  }
  std::uint8_t extra = 0;
  Require(read(file.Get(), &extra, 1) == 0, "session file changed during read");
  return bytes;
}

void Session::Publish(std::string_view state)
{
  std::string body = "KSE1 " + std::to_string(m_ack) + " " + std::string(m_status) +
                     " " + std::string(state) + "\n";
  if (state == "ready" && m_pose.generation == m_generation)
  {
    std::ostringstream pose;
    pose.imbue(std::locale::classic());
    const auto& [x, y, z] = m_pose.position;
    pose << "pose " << m_pose.generation << ' ' << m_pose.frame << ' ' << x << ' ' << y << ' ' << z
         << ' ' << -std::sin(m_pose.yaw) << " 0 " << -std::cos(m_pose.yaw) << ' ' << m_pose.yaw << " 0\n";
    body += pose.str();
  }
  const auto begin = m_event > m_events.size() ? m_event - m_events.size() + 1 : 1;
  for (std::uint64_t i = begin; i <= m_event; ++i)
  {
    const auto& event = m_events[(i - 1) % m_events.size()];
    body += std::to_string(event.sequence) + " " + event.name + " " + std::to_string(event.tag) + "\n";
  }
  File file(openat(m_directory, "state.tmp",
                   O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK, 0600));
  Require(file.Get() >= 0, "cannot create session output");
  try
  {
    for (std::size_t offset = 0; offset < body.size();)
    {
      const auto count = write(file.Get(), body.data() + offset, body.size() - offset);
      if (count < 0 && errno == EINTR)
        continue;
      Require(count > 0, "cannot write session output");
      offset += static_cast<std::size_t>(count);
    }
    Require(renameat(m_directory, "state.tmp", m_directory, "state") == 0,
            "cannot publish session output");
  }
  catch (...)
  {
    unlinkat(m_directory, "state.tmp", 0);
    throw;
  }
}

void Session::Selected(const Object& object)
{
  Require(m_event < UINT32_MAX, "event sequence exhausted");
  auto& event = m_events[m_event % m_events.size()];
  event = {m_event + 1, object.name, object.tag};
  ++m_event;
  Publish("ready");
}

void Session::UpdatePose(unsigned frame, const Vec3& position, float yaw)
{
  using namespace std::chrono_literals;
  const auto now = Clock::now();
  if (now < m_nextPose || (m_pose.generation == m_generation &&
      m_pose.position == position && m_pose.yaw == yaw))
    return;
  m_pose = {frame, m_generation, position, yaw};
  m_nextPose = now + 100ms;
  Publish("ready");
}

bool Session::Poll(Scene& scene, const std::function<void(const Scene&)>& upload)
{
  using namespace std::chrono_literals;
  const auto now = Clock::now();
  // Kodi pauses RunFrame while its modal game menu is open. Count game time
  // without charging a suspended interval to a still-owned session.
  m_idle += std::min(now - m_lastFrame, std::chrono::duration_cast<Clock::duration>(250ms));
  m_lastFrame = now;
  if (now < m_nextPoll)
    return false;
  m_nextPoll = now + 100ms;
  if (flock(m_launcher, LOCK_SH | LOCK_NB) != -1 || errno != EWOULDBLOCK || m_idle >= 6s)
  {
    Close("expired");
    return true;
  }
  try
  {
    auto bytes = Read("command", MaxCommandBytes, true);
    if (bytes.empty())
      return false;
    std::string frame(bytes.begin(), bytes.end());
    if (frame == m_wire)
      return false;
    m_wire = std::move(frame);
    std::string_view remaining(m_wire);
    if (remaining.back() != '\n' || !remaining.starts_with("KSE1 "))
      throw std::runtime_error("invalid command framing");
    auto header = Take(remaining, '\n');
    header.remove_prefix(5);
    const auto sequence = Parse(header, 1U, UINT32_MAX - 1);
    if (sequence != m_ack + 1)
    {
      m_status = "sequence";
      Publish("ready");
      return false;
    }
    m_ack = sequence;
    try
    {
      const bool quit = Apply(remaining, scene, upload);
      m_idle = {};
      m_status = "ok";
      if (quit)
      {
        Close();
        return true;
      }
    }
    catch (const std::exception&)
    {
      m_status = "rejected";
    }
  }
  catch (const std::exception&)
  {
    if (m_status == "invalid")
      return false;
    m_status = "invalid";
  }
  Publish("ready");
  return false;
}

bool Session::Apply(std::string_view remaining, Scene& scene,
                    const std::function<void(const Scene&)>& upload)
{
  Require(!remaining.empty(), "empty batch");
  std::vector<Change> staged;
  std::optional<Scene> candidate;
  unsigned count = 0;
  while (!remaining.empty())
  {
    Require(++count <= MaxBatch, "oversized batch");
    auto line = Take(remaining, '\n');
    Require(!line.empty() && line.back() != ' ', "invalid command line");
    const auto verb = Take(line, ' ');
    if (verb == "ping" || verb == "quit")
    {
      Require(line.empty() && count == 1 && remaining.empty(), "unexpected command arguments");
      return verb == "quit";
    }
    if (verb == "load")
    {
      Require(count == 1, "load must be first in the batch");
      const auto slot = Parse(line, 0U, MaxSlots - 1);
      candidate = LoadScene(Read(("scene-" + std::to_string(slot) + ".asset").c_str(), MaxSceneBytes));
      continue;
    }
    const auto name = Take(line, ' ');
    const auto& target = candidate ? *candidate : scene;
    const auto it = std::find_if(target.begin(), target.end(), [&](const Object& object) {
      return name == object.name;
    });
    Require(ValidName(name) && it != target.end(), "unknown object name");
    auto& change = staged.emplace_back();
    change.object = static_cast<std::size_t>(it - target.begin());
    if (verb == "transform")
    {
      Vec3 offset{};
      for (auto& value : offset)
        value = Parse(Take(line, ' '), -50.0f, 50.0f);
      change.offset = offset;
      change.yaw = Parse(line, -7.0f, 7.0f);
    }
    else if (verb == "tag")
      change.tag = Parse(line, 0U, UINT32_MAX);
    else if (verb == "texture")
    {
      Require(std::none_of(staged.begin(), staged.end() - 1, [&](const Change& previous) {
                return previous.object == change.object && previous.texture.has_value();
              }), "only one texture change per object and batch");
      std::size_t pixels = 0;
      for (const auto& previous : staged)
        if (previous.texture)
          pixels += std::size_t(previous.texture->width) * previous.texture->height;
      Require(pixels < MaxPixels, "texture batch exceeds pixel budget");
      const auto slot = Parse(line, 0U, MaxSlots - 1);
      change.texture = DecodeImage(Read(("tex-" + std::to_string(slot) + ".img").c_str(), MaxImageBytes));
      Require(pixels + std::size_t(change.texture->width) * change.texture->height <= MaxPixels,
              "texture batch exceeds pixel budget");
    }
    else
      throw std::runtime_error("unknown command");
  }
  const bool replaced = candidate.has_value();
  const bool uploadNeeded = replaced ||
      std::any_of(staged.begin(), staged.end(), [](const Change& change) { return change.texture.has_value(); });
  if (uploadNeeded && !candidate)
    candidate = scene;
  auto& target = candidate ? *candidate : scene;
  for (auto& change : staged)
  {
    auto& object = target[change.object];
    if (change.offset)
    {
      object.offset = *change.offset;
      object.yaw = change.yaw;
    }
    if (change.tag)
      object.tag = *change.tag;
    if (change.texture)
      object.texture = std::move(*change.texture);
  }
  if (uploadNeeded)
  {
    std::size_t pixels = 0;
    for (const auto& object : target)
      pixels += std::size_t(object.texture.width) * object.texture.height;
    Require(pixels <= MaxPixels, "combined texture storage exceeds pixel budget");
    upload(target);
    scene = std::move(*candidate);
    if (replaced)
      ++m_generation;
  }
  return false;
}
}
