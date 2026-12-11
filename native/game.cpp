// SPDX-License-Identifier: GPL-2.0-or-later
#include <kodi/addon-instance/Game.h>

#include "renderer.hpp"
#include "scene.hpp"
#include "session.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <exception>
#include <limits>
#include <string_view>

namespace
{
using Clock = std::chrono::steady_clock;
constexpr unsigned Width = 1920, Height = 1080;
constexpr double FramesPerSecond = 30.0;
constexpr float Aspect = static_cast<float>(Width) / Height;

class Game final : public kodi::addon::CAddonBase, public kodi::addon::CInstanceGame
{
public:
  GAME_ERROR LoadStandalone() override
  {
    m_scene = kse::MakeDiagnosticScene(true);
    m_diagnostic = true;
    return Begin();
  }

  GAME_ERROR LoadGame(const std::string& path) override
  {
    try
    {
      m_scene = m_session.Open(kodi::addon::GetUserPath(), path);
      m_diagnostic = false;
      const auto result = Begin();
      if (result != GAME_ERROR_NO_ERROR)
      {
        m_session.Close("load-failed");
        return result;
      }
      return GAME_ERROR_NO_ERROR;
    }
    catch (const std::exception& error)
    {
      m_session.Close("load-failed");
      kodi::Log(ADDON_LOG_ERROR, "KSE scene load failed: %s", error.what());
      return GAME_ERROR_FAILED;
    }
  }

  GAME_ERROR GetGameTiming(game_system_timing& timing) override
  {
    timing.fps = FramesPerSecond;
    timing.sample_rate = 48000.0;
    return GAME_ERROR_NO_ERROR;
  }

  bool RequiresGameLoop() override { return true; }

  GAME_ERROR HwContextReset() override
  {
    try
    {
      m_renderer.Initialize([this](const char* name) { return HwGetProcAddress(name); }, m_gles);
      m_renderer.Upload(m_scene);
      kodi::Log(ADDON_LOG_INFO, "KSE context reset | %s | %ux%u %.0f fps request",
                m_renderer.Info().c_str(), Width, Height, FramesPerSecond);
      return GAME_ERROR_NO_ERROR;
    }
    catch (const std::exception& error)
    {
      kodi::Log(ADDON_LOG_ERROR, "KSE context reset failed: %s", error.what());
      m_renderer.Destroy();
      return GAME_ERROR_FAILED;
    }
  }

  GAME_ERROR HwContextDestroy() override
  {
    m_renderer.Destroy();
    kodi::Log(ADDON_LOG_INFO, "KSE context destroyed after %u submitted frames", m_frames);
    return GAME_ERROR_NO_ERROR;
  }

  GAME_ERROR UnloadGame() override
  {
    m_session.Close();
    m_renderer.Abandon();
    m_stream.Close();
    m_scene.clear();
    m_pressed.store(0);
    m_actions.store(0);
    kodi::Log(ADDON_LOG_INFO, "KSE game unloaded");
    return GAME_ERROR_NO_ERROR;
  }

  GAME_ERROR Reset() override
  {
    m_camera = {0, 0.12f, 6};
    m_yaw = 0;
    m_selected = 0;
    return GAME_ERROR_NO_ERROR;
  }

  game_input_topology* GetTopology() override { return &m_topology; }

  bool EnableKeyboard(bool enable, const std::string& controller) override
  {
    if (enable)
      kodi::Log(ADDON_LOG_INFO, "KSE keyboard enabled: %s", controller.c_str());
    return controller == "game.controller.keyboard";
  }
  bool ConnectController(bool, const std::string&, const std::string&) override { return true; }

  bool HasFeature(const std::string&, const std::string& feature) override
  {
    return ActionFor(feature) != 0;
  }

  bool InputEvent(const game_input_event& event) override
  {
    if (!event.feature_name || (event.type != GAME_INPUT_EVENT_KEY &&
                               event.type != GAME_INPUT_EVENT_DIGITAL_BUTTON))
      return false;
    const unsigned action = ActionFor(event.feature_name);
    if (action == 0)
      return false;
    const bool pressed = event.type == GAME_INPUT_EVENT_KEY ? event.key.pressed :
                                                              event.digital_button.pressed;
    if (pressed)
    {
      if ((m_pressed.fetch_or(action) & action) == 0)
        m_actions.fetch_or(action);
    }
    else
      m_pressed.fetch_and(~action);
    return true;
  }

  GAME_ERROR RunFrame() override
  {
    try
    {
      const auto start = Clock::now();
      if (m_session.IsOpen())
      {
        if (m_frames == 0)
          m_session.Ready();
        if (m_session.Poll(m_scene, [this](const auto& scene) { m_renderer.Upload(scene); }))
        {
          CloseGame();
          return GAME_ERROR_NO_ERROR;
        }
        m_selected %= m_scene.size();
      }
      if (m_scene[m_selected].name.starts_with("decor_"))
        MoveSelection(1);
      const unsigned actions = m_actions.exchange(0);
      if (actions & Back)
      {
        CloseGame();
        return GAME_ERROR_NO_ERROR;
      }
      UpdateInput(actions);
      if (m_diagnostic)
      {
        if (m_frames == 60)
        {
          auto cube = kse::MakeDiagnosticScene(false);
          m_renderer.Upload(cube);
          m_scene = std::move(cube);
          kodi::Log(ADDON_LOG_INFO, "KSE diagnostic switched from triangle to textured cube");
        }
        if (m_frames >= 60)
          m_scene[0].yaw = std::fmod(m_frames / 45.0f, 6.2831853f);
      }
      Render();
      ++m_frames;
      if (m_session.IsOpen())
        m_session.UpdatePose(m_frames, m_camera, m_yaw);
      if (m_frames == 1)
        kodi::Log(ADDON_LOG_INFO, "KSE first frame submitted to Kodi framebuffer");
      RecordFrame(start);
      return GAME_ERROR_NO_ERROR;
    }
    catch (const std::exception& error)
    {
      kodi::Log(ADDON_LOG_ERROR, "KSE frame failed: %s", error.what());
      CloseGame();
      return GAME_ERROR_FAILED;
    }
  }

private:
  enum Action : unsigned
  {
    Left = 1, Right = 2, Forward = 4, Backward = 8, Confirm = 16, Back = 32,
    MoveLeft = 64, MoveRight = 128, TurnLeft = 256, TurnRight = 512,
  };

  static unsigned ActionFor(std::string_view name)
  {
    if (name == "left") return Left;
    if (name == "right") return Right;
    if (name == "up" || name == "w") return Forward;
    if (name == "down" || name == "s") return Backward;
    if (name == "enter" || name == "space" || name == "a") return Confirm;
    if (name == "escape" || name == "backspace" || name == "b" || name == "back") return Back;
    if (name == "q") return MoveLeft;
    if (name == "e") return MoveRight;
    if (name == "j") return TurnLeft;
    if (name == "l") return TurnRight;
    return 0;
  }

  void MoveSelection(int direction)
  {
    const auto step = direction > 0 ? 1 : m_scene.size() - 1;
    for (std::size_t count = 0; count < m_scene.size(); ++count)
    {
      m_selected = (m_selected + step) % m_scene.size();
      if (!m_scene[m_selected].name.starts_with("decor_"))
        return;
    }
  }

  void UpdateInput(unsigned actions)
  {
    if (actions & Left)
      MoveSelection(-1);
    if (actions & Right)
      MoveSelection(1);
    const int turn = int(bool(actions & TurnLeft)) - int(bool(actions & TurnRight));
    m_yaw = std::remainder(m_yaw + 0.35f * turn, 6.2831853f);
    const auto forward = 0.35f * (int(bool(actions & Forward)) - int(bool(actions & Backward)));
    const auto right = 0.35f * (int(bool(actions & MoveRight)) - int(bool(actions & MoveLeft)));
    const auto sine = std::sin(m_yaw), cosine = std::cos(m_yaw);
    m_camera[0] = std::clamp(m_camera[0] + right * cosine - forward * sine, -4.0f, 4.0f);
    m_camera[2] = std::clamp(m_camera[2] - right * sine - forward * cosine, 2.0f, 12.0f);
    if (actions & Confirm)
    {
      kodi::Log(ADDON_LOG_DEBUG, "KSE confirmed %s tag %u", m_scene[m_selected].name.c_str(),
                m_scene[m_selected].tag);
      if (m_session.IsOpen())
        m_session.Selected(m_scene[m_selected]);
    }
    if (actions & (Left | Right | Forward | Backward | MoveLeft | MoveRight))
      kodi::Log(ADDON_LOG_DEBUG, "KSE input selected %s camera %.2f %.2f",
                m_scene[m_selected].name.c_str(), m_camera[0], m_camera[2]);
  }

  GAME_ERROR Begin()
  {
    Reset();
    m_frames = 0;
    m_sample = 0;
    m_previousFrame = {};
    m_pressed.store(0);
    m_actions.store(0);
    game_hw_rendering_properties properties{};
    properties.depth = true;
    properties.bottom_left_origin = true;
    properties.context_type = GAME_HW_CONTEXT_OPENGLES3;
    properties.version_major = 3;
    m_gles = EnableHardwareRendering(properties);
    if (!m_gles)
    {
      properties.context_type = GAME_HW_CONTEXT_OPENGL_CORE;
      properties.version_minor = 3;
      if (!EnableHardwareRendering(properties))
      {
        kodi::Log(ADDON_LOG_ERROR, "KSE: Piers rejected both GLES 3 and desktop GL 3.3 Game contexts");
        return GAME_ERROR_REJECTED;
      }
    }
    game_stream_properties stream{};
    stream.type = GAME_STREAM_HW_FRAMEBUFFER;
    stream.hw_framebuffer = {Width, Height, Aspect};
    if (!m_stream.Open(stream))
    {
      kodi::Log(ADDON_LOG_ERROR, "KSE: RetroPlayer could not open its hardware framebuffer stream");
      return GAME_ERROR_FAILED;
    }
    return GAME_ERROR_NO_ERROR;
  }

  void Render()
  {
    game_stream_buffer buffer{};
    buffer.type = GAME_STREAM_HW_FRAMEBUFFER;
    if (!m_stream.GetBuffer(Width, Height, buffer))
      throw std::runtime_error("RetroPlayer did not provide a framebuffer");
    try
    {
      const auto target = buffer.hw_framebuffer.framebuffer;
      if (buffer.type != GAME_STREAM_HW_FRAMEBUFFER || target > std::numeric_limits<unsigned>::max())
        throw std::runtime_error("RetroPlayer returned an invalid framebuffer handle");
      m_renderer.Draw(static_cast<unsigned>(target), Width, Height, m_scene, m_camera, m_yaw,
                      m_diagnostic ? m_scene.size() : m_selected);
      game_stream_packet packet{};
      packet.type = GAME_STREAM_HW_FRAMEBUFFER;
      packet.hw_framebuffer = {target, Width, Height, Aspect, GAME_VIDEO_ROTATION_0};
      m_stream.AddData(packet);
    }
    catch (...)
    {
      m_stream.ReleaseBuffer(buffer);
      throw;
    }
    m_stream.ReleaseBuffer(buffer);
  }

  void RecordFrame(Clock::time_point start)
  {
    if (m_previousFrame == Clock::time_point{})
    {
      m_previousFrame = start;
      return;
    }
    using Ms = std::chrono::duration<float, std::milli>;
    m_frameGap[m_sample] = Ms(start - m_previousFrame).count();
    m_submitTime[m_sample] = Ms(Clock::now() - start).count();
    m_previousFrame = start;
    if (++m_sample != m_frameGap.size())
      return;
    m_sample = 0;
    std::sort(m_frameGap.begin(), m_frameGap.end());
    std::sort(m_submitTime.begin(), m_submitTime.end());
    kodi::Log(ADDON_LOG_INFO,
              "KSE 240 game frames, ms p50/p95/p99 | callback gap %.2f %.2f %.2f | CPU submit %.2f %.2f %.2f",
              m_frameGap[119], m_frameGap[227], m_frameGap[237],
              m_submitTime[119], m_submitTime[227], m_submitTime[237]);
  }

  game_input_device m_keyboard{"game.controller.keyboard", nullptr, nullptr, 0};
  game_input_device m_gamepad{"game.controller.default", nullptr, nullptr, 0};
  std::array<game_input_port, 2> m_ports{{
      {GAME_PORT_KEYBOARD, "keyboard", false, true, &m_keyboard, 1},
      {GAME_PORT_CONTROLLER, "1", false, true, &m_gamepad, 1},
  }};
  game_input_topology m_topology{m_ports.data(), static_cast<unsigned>(m_ports.size()), 2};
  CStream m_stream;
  kse::Session m_session;
  kse::Renderer m_renderer;
  kse::Scene m_scene;
  std::atomic<unsigned> m_pressed{0}, m_actions{0};
  bool m_diagnostic = false, m_gles = false;
  kse::Vec3 m_camera{0, 0.12f, 6};
  float m_yaw = 0;
  std::size_t m_selected = 0;
  unsigned m_frames = 0;
  std::array<float, 240> m_frameGap{}, m_submitTime{};
  std::size_t m_sample = 0;
  Clock::time_point m_previousFrame{};
};
}

ADDONCREATOR(Game)
