// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace kse
{
constexpr std::size_t MaxSceneBytes = 4 * 1024 * 1024;
constexpr std::size_t MaxImageBytes = 2 * 1024 * 1024;
constexpr std::size_t MaxObjects = 16;
using Mat4 = std::array<float, 16>;
using Vec3 = std::array<float, 3>;
using Color = std::array<float, 4>;

struct Vertex
{
  Vec3 position;
  Vec3 normal;
  std::array<float, 2> uv;
};

struct Image
{
  int width = 1;
  int height = 1;
  std::vector<std::uint8_t> pixels{255, 255, 255, 255};
};

struct Object
{
  std::string name;
  Mat4 transform;
  Vec3 offset{};
  float yaw = 0;
  Color color{1, 1, 1, 1};
  std::vector<Vertex> vertices;
  std::vector<std::uint32_t> indices;
  Image texture;
  std::uint32_t tag = 0;
};

using Scene = std::vector<Object>;

bool ValidName(std::string_view name);
Image DecodeImage(std::span<const std::uint8_t> bytes);
Scene LoadScene(std::span<const std::uint8_t> bytes);
Scene MakeDiagnosticScene(bool triangle);
Mat4 Identity();
Mat4 Multiply(const Mat4& a, const Mat4& b);
Mat4 Translation(float x, float y, float z);
Mat4 Rotation(float pitch, float yaw);
Mat4 Perspective(float aspect);
}
