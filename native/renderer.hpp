// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "scene.hpp"

#include <functional>
#include <memory>

namespace kse
{
using GlProc = void (*)();
using GlResolver = std::function<GlProc(const char*)>;

class Renderer
{
public:
  Renderer();
  ~Renderer();
  Renderer(const Renderer&) = delete;
  Renderer& operator=(const Renderer&) = delete;

  void Initialize(const GlResolver& resolve, bool gles);
  void Destroy();
  void Abandon();
  void Upload(const Scene& scene);
  void Draw(unsigned framebuffer, unsigned width, unsigned height, const Scene& scene,
            const Vec3& camera, float yaw, std::size_t selected);
  const std::string& Info() const;

private:
  struct State;
  std::unique_ptr<State> m_state;
};
}
