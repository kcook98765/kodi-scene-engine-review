// SPDX-License-Identifier: GPL-2.0-or-later
#include "scene.hpp"
#include "session.hpp"

#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <thread>

namespace
{
using namespace std::chrono_literals;
namespace fs = std::filesystem;

void Check(bool result, std::string_view label)
{
  if (!result)
    throw std::runtime_error(std::string(label));
}

std::string Read(const fs::path& image)
{
  std::ifstream stream(image, std::ios::binary);
  if (!stream)
    throw std::runtime_error("test fixture missing");
  return {std::istreambuf_iterator<char>(stream), {}};
}

kse::Scene Load(const fs::path& file)
{
  const auto input = Read(file);
  return kse::LoadScene({reinterpret_cast<const std::uint8_t*>(input.data()), input.size()});
}

void Write(const fs::path& path, std::string_view content)
{
  std::ofstream file(path, std::ios::binary | std::ios::trunc);
  file << content;
  Check(static_cast<bool>(file), "test could not write private fixture");
}

template<typename Operation>
void Rejected(Operation action, std::string_view label)
{
  try { action(); } catch (const std::runtime_error&) { return; }
  throw std::runtime_error(std::string(label));
}

void SessionChecks(const fs::path& fixtures)
{
  const auto profile = fixtures / "profile";
  const auto root = profile / "sessions";
  const auto dir = root / "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
  fs::create_directories(dir);
  const auto path = dir / "scene.kse";
  Write(path, Read(fixtures / "valid.gltf"));
  const int owner = open((root / "owner.lock").c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0600);
  Check(owner >= 0, "owner file open");
  kse::Session session;
  Rejected([&] { session.Open(profile.string(), path.string()); }, "require an owned session lease");
  Check(flock(owner, LOCK_EX | LOCK_NB) == 0, "lock fixture owner");
  Rejected([&] { session.Open(profile.string(), (fixtures / "valid.gltf").string()); },
           "reject non-session path");
  const int launcher = open((dir / "launcher.lock").c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0600);
  Check(launcher >= 0, "launcher lock open");
  Rejected([&] { session.Open(profile.string(), path.string()); }, "require an exact launcher lease");
  Check(flock(launcher, LOCK_EX | LOCK_NB) == 0, "lock exact launcher lease");
  auto scene = session.Open(profile.string(), path.string());
  kse::Session other;
  Rejected([&] { other.Open(profile.string(), path.string()); }, "prevent a second engine claim");
  session.Ready();
  session.UpdatePose(1, {0, 0.12f, 6}, 0);
  Check(Read(dir / "state").find("pose 1 1 0 0.12 6") != std::string::npos, "initial pose missing");
  unsigned uploads = 0;
  const auto upload = [&](const kse::Scene&) { ++uploads; };
  const auto batch = [&](std::string_view command, std::string_view expected) {
    Write(dir / "command", command);
    std::this_thread::sleep_for(105ms);
    const bool quit = session.Poll(scene, upload);
    Check(Read(dir / "state").starts_with(expected), expected);
    return quit;
  };
  Check(!batch("KSE1 1\ntag beacon 7\ntransform beacon 1 0 0 0.5\n", "KSE1 1 ok ready\n"),
        "ordinary update ended session");
  Check(scene[0].tag == 7 && scene[0].offset[0] == 1 && uploads == 0, "batch state or upload invalid");
  batch("KSE1 2\ntag beacon 99\ntransform missing 1 0 0 0\n", "KSE1 2 rejected ready\n");
  Check(scene[0].tag == 7, "invalid batch partially applied");
  batch("KSE1 2\ntag beacon 99\n", "KSE1 2 sequence ready\n");
  batch("KSE1 3\ntransform beacon nan 0 0 0\n", "KSE1 3 rejected ready\n");
  batch("KSE2 4\nping\n", "KSE1 3 invalid ready\n");
  std::string overBatch = "KSE1 4\n";
  for (unsigned i = 0; i < 33; ++i)
    overBatch += "tag beacon 10\n";
  batch(overBatch, "KSE1 4 rejected ready\n");
  Check(scene[0].tag == 7, "oversize batch partially applied");
  fs::create_symlink(fixtures / "valid.gltf", dir / "scene-0.asset");
  batch("KSE1 5\nload 0\n", "KSE1 5 rejected ready\n");
  Write(dir / "scene-1.asset", Read(fixtures / "valid.glb"));
  batch("KSE1 6\nload 1\ntag beacon 13\n", "KSE1 6 ok ready\n");
  Check(uploads == 1 && scene[0].tag == 13, "scene replacement failed");
  Check(Read(dir / "state").find("pose ") == std::string::npos, "replaced scene retained stale pose");
  session.UpdatePose(2, {1, 0.12f, 6}, 0.35f);
  Check(Read(dir / "state").find("pose 2 2 1 0.12 6") != std::string::npos, "replacement pose missing");
  session.Selected(scene[0]);
  Check(Read(dir / "state").ends_with("1 beacon 13\n"), "wrong published event");
  Check(batch("KSE1 7\nquit\n", "KSE1 7 ok closed\n"), "quit did not close owned session");
  Check(!session.IsOpen(), "session lease retained after quit");
  close(launcher);
  close(owner);
}
}

int main(int argc, char** argv)
{
  try
  {
    Check(argc == 2, "fixture folder argument required");
    const fs::path root(argv[1]);
    umask(0077);
    for (const char* scene : {"valid.gltf", "valid.glb"})
    {
      auto loaded = Load(root / scene);
      Check(loaded.size() == 4 && loaded[0].texture.width == 64 && loaded[0].name == "beacon",
            "authored scene did not unpack as expected");
    }
    for (const char* scene : {"external.gltf", "duplicate.gltf", "bounds.gltf", "views.gltf", "sparse.gltf",
                              "remote.gltf", "invalidimage.gltf", "cycle.gltf", "depth.gltf", "badpath.gltf", "empty.gltf"})
      Rejected([&] { Load(root / scene); }, scene);
    Check(!kse::ValidName("") && !kse::ValidName("bad/name") && kse::ValidName("film-1"), "name validation");
    Check(kse::Multiply(kse::Identity(), kse::Translation(1, 2, 3))[13] == 2, "matrix multiplication");
    SessionChecks(root);
    std::cout << "PASS: glTF, GLB, 11 invalid assets, math, leases, symlink refusal, frame bounds, "
                 "batch rollback, replay, event, scene replacement and termination\n";
    return 0;
  }
  catch (const std::exception& error)
  {
    std::cerr << "FAIL: " << error.what() << '\n';
    return 1;
  }
}
