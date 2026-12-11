// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "scene.hpp"

#include <array>
#include <chrono>
#include <functional>
#include <string_view>

namespace kse
{
class Session
{
public:
  Session() = default;
  ~Session();
  Session(const Session&) = delete;
  Session& operator=(const Session&) = delete;

  Scene Open(std::string_view profile, std::string_view launch);
  bool IsOpen() const { return m_directory >= 0; }
  void Ready();
  void Close(std::string_view reason = "closed") noexcept;
  bool Poll(Scene& scene, const std::function<void(const Scene&)>& upload);
  void Selected(const Object& object);
  void UpdatePose(unsigned frame, const Vec3& position, float yaw);

private:
  struct Event
  {
    std::uint32_t sequence = 0;
    std::string name;
    std::uint32_t tag = 0;
  };

  struct Pose
  {
    unsigned frame = 0, generation = 0;
    Vec3 position{};
    float yaw = 0;
  };

  void Publish(std::string_view state);
  bool Apply(std::string_view body, Scene& scene, const std::function<void(const Scene&)>& upload);
  std::vector<std::uint8_t> Read(const char* name, std::size_t limit, bool missingOk = false);

  int m_directory = -1, m_lease = -1, m_launcher = -1;
  std::uint32_t m_ack = 0, m_event = 0;
  unsigned m_generation = 1;
  Pose m_pose;
  std::array<Event, 16> m_events;
  std::string m_wire;
  std::string_view m_status = "ok";
  std::chrono::steady_clock::time_point m_lastFrame, m_nextPoll, m_nextPose;
  std::chrono::steady_clock::duration m_idle{};
};
}
