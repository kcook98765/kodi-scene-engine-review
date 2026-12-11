// SPDX-License-Identifier: GPL-2.0-or-later
#include "renderer.hpp"

#include <array>
#include <cstddef>
#include <stdexcept>
#include <string_view>

namespace kse
{
namespace
{
using UInt = unsigned;
using Int = int;
using Byte = unsigned char;
using Size = std::ptrdiff_t;
#ifdef _WIN32
#define KSE_GL_CALL __stdcall
#else
#define KSE_GL_CALL
#endif

#define GL_FUNCTIONS(X) \
  X(const Byte*, GetString, (UInt)) \
  X(UInt, GetError, ()) \
  X(void, BindFramebuffer, (UInt, UInt)) \
  X(UInt, CheckFramebufferStatus, (UInt)) \
  X(void, GetFramebufferAttachmentParameteriv, (UInt, UInt, UInt, Int*)) \
  X(void, Viewport, (Int, Int, Int, Int)) \
  X(void, Enable, (UInt)) \
  X(void, DepthFunc, (UInt)) \
  X(void, ClearColor, (float, float, float, float)) \
  X(void, Clear, (UInt)) \
  X(UInt, CreateShader, (UInt)) \
  X(void, ShaderSource, (UInt, Int, const char* const*, const Int*)) \
  X(void, CompileShader, (UInt)) \
  X(void, GetShaderiv, (UInt, UInt, Int*)) \
  X(void, GetShaderInfoLog, (UInt, Int, Int*, char*)) \
  X(void, DeleteShader, (UInt)) \
  X(UInt, CreateProgram, ()) \
  X(void, AttachShader, (UInt, UInt)) \
  X(void, LinkProgram, (UInt)) \
  X(void, GetProgramiv, (UInt, UInt, Int*)) \
  X(void, GetProgramInfoLog, (UInt, Int, Int*, char*)) \
  X(void, DeleteProgram, (UInt)) \
  X(void, UseProgram, (UInt)) \
  X(Int, GetUniformLocation, (UInt, const char*)) \
  X(void, UniformMatrix4fv, (Int, Int, Byte, const float*)) \
  X(void, Uniform4fv, (Int, Int, const float*)) \
  X(void, Uniform1f, (Int, float)) \
  X(void, Uniform1i, (Int, Int)) \
  X(void, GenVertexArrays, (Int, UInt*)) \
  X(void, BindVertexArray, (UInt)) \
  X(void, DeleteVertexArrays, (Int, const UInt*)) \
  X(void, GenBuffers, (Int, UInt*)) \
  X(void, BindBuffer, (UInt, UInt)) \
  X(void, BufferData, (UInt, Size, const void*, UInt)) \
  X(void, DeleteBuffers, (Int, const UInt*)) \
  X(void, EnableVertexAttribArray, (UInt)) \
  X(void, VertexAttribPointer, (UInt, Int, UInt, Byte, Int, const void*)) \
  X(void, GenTextures, (Int, UInt*)) \
  X(void, ActiveTexture, (UInt)) \
  X(void, BindTexture, (UInt, UInt)) \
  X(void, TexImage2D, (UInt, Int, Int, Int, Int, Int, UInt, UInt, const void*)) \
  X(void, TexParameteri, (UInt, UInt, Int)) \
  X(void, DeleteTextures, (Int, const UInt*)) \
  X(void, DrawElements, (UInt, Int, UInt, const void*))

struct Gl
{
#define MEMBER(result, name, args) result (KSE_GL_CALL *name) args = nullptr;
  GL_FUNCTIONS(MEMBER)
#undef MEMBER

  explicit Gl(const GlResolver& resolve)
  {
#define LOAD(result, name, args) \
    name = reinterpret_cast<decltype(name)>(resolve("gl" #name)); \
    if (!name) throw std::runtime_error("missing GL function gl" #name);
    GL_FUNCTIONS(LOAD)
#undef LOAD
  }
};
#undef GL_FUNCTIONS
#undef KSE_GL_CALL

constexpr UInt Framebuffer = 0x8D40, FramebufferComplete = 0x8CD5;
constexpr UInt DepthAttachment = 0x8D00, AttachmentDepthSize = 0x8216;
constexpr UInt ColorBufferBit = 0x4000, DepthBufferBit = 0x0100, DepthTest = 0x0B71, Less = 0x0201;
constexpr UInt VertexShader = 0x8B31, FragmentShader = 0x8B30, CompileStatus = 0x8B81;
constexpr UInt LinkStatus = 0x8B82, RendererString = 0x1F01, VersionString = 0x1F02;
constexpr UInt ArrayBuffer = 0x8892, ElementArray = 0x8893, StaticDraw = 0x88E4;
constexpr UInt Float = 0x1406, UnsignedByte = 0x1401, UnsignedInt = 0x1405, Triangles = 0x0004;
constexpr UInt Rgba = 0x1908, Rgba8 = 0x8058, Texture2D = 0x0DE1, Texture0 = 0x84C0;
constexpr UInt MagFilter = 0x2800, MinFilter = 0x2801, WrapS = 0x2802, WrapT = 0x2803;
constexpr Int Linear = 0x2601, Clamp = 0x812F;

constexpr const char* VertexSource = R"(
layout(location = 0) in vec3 position;
layout(location = 1) in vec3 normal;
layout(location = 2) in vec2 coordinates;
uniform mat4 mvp;
uniform mat4 model;
out vec2 uv;
out vec3 worldNormal;
void main() {
  gl_Position = mvp * vec4(position, 1.0);
  mat3 basis = mat3(model);
  worldNormal = abs(determinant(basis)) > 0.000001 ?
      transpose(inverse(basis)) * normal : normal;
  uv = coordinates;
}
)";
constexpr const char* FragmentSource = R"(
in vec2 uv;
in vec3 worldNormal;
uniform sampler2D colourTexture;
uniform vec4 tint;
uniform float highlighted;
out vec4 fragment;
void main() {
  vec3 normal = worldNormal / max(length(worldNormal), 0.0001);
  float diffuse = max(dot(normal, normalize(vec3(0.4, 0.65, 1.0))), 0.0);
  vec3 rgb = (texture(colourTexture, uv) * tint).rgb * (0.40 + 0.60 * diffuse);
  fragment = vec4(mix(rgb, vec3(0.85, 0.54, 0.15), highlighted * 0.25), 1.0);
}
)";

UInt Compile(const Gl& gl, bool gles, UInt type, const char* source)
{
  const UInt shader = gl.CreateShader(type);
  if (shader == 0)
    throw std::runtime_error("cannot allocate shader");
  const char* const sources[2]{gles ? "#version 300 es\nprecision highp float;\n" :
                                      "#version 330 core\n", source};
  gl.ShaderSource(shader, 2, sources, nullptr);
  gl.CompileShader(shader);
  Int success = 0;
  gl.GetShaderiv(shader, CompileStatus, &success);
  if (success)
    return shader;
  std::array<char, 512> log{};
  gl.GetShaderInfoLog(shader, log.size(), nullptr, log.data());
  gl.DeleteShader(shader);
  throw std::runtime_error(std::string("shader compile failed: ") + log.data());
}

std::string DriverString(const Gl& gl, UInt key)
{
  const auto* value = reinterpret_cast<const char*>(gl.GetString(key));
  if (!value)
    throw std::runtime_error("GL context is not current");
  return value;
}
}

struct Renderer::State
{
  struct Mesh
  {
    UInt vao = 0, vbo = 0, ibo = 0, texture = 0;
    Int elements = 0;
  };

  explicit State(const GlResolver& resolve) : gl(resolve) {}

  void DeleteMeshes(std::vector<Mesh>& meshes) const
  {
    gl.BindVertexArray(0);
    for (const auto& mesh : meshes)
    {
      gl.DeleteVertexArrays(1, &mesh.vao);
      gl.DeleteBuffers(1, &mesh.vbo);
      gl.DeleteBuffers(1, &mesh.ibo);
      gl.DeleteTextures(1, &mesh.texture);
    }
    meshes.clear();
  }

  Gl gl;
  std::string info;
  UInt program = 0;
  Int mvp = -1, model = -1, tint = -1, highlighted = -1;
  std::vector<Mesh> meshes;
  UInt verifiedFramebuffer = 0;
};

Renderer::Renderer() = default;
Renderer::~Renderer() = default;

void Renderer::Initialize(const GlResolver& resolve, bool gles)
{
  Abandon();
  auto state = std::make_unique<State>(resolve);
  auto& gl = state->gl;
  state->info = DriverString(gl, RendererString) + " | " + DriverString(gl, VersionString);
  UInt vertex = 0, fragment = 0;
  try
  {
    vertex = Compile(gl, gles, VertexShader, VertexSource);
    fragment = Compile(gl, gles, FragmentShader, FragmentSource);
    state->program = gl.CreateProgram();
    if (state->program == 0)
      throw std::runtime_error("cannot allocate shader program");
    gl.AttachShader(state->program, vertex);
    gl.AttachShader(state->program, fragment);
    gl.LinkProgram(state->program);
    Int success = 0;
    gl.GetProgramiv(state->program, LinkStatus, &success);
    if (!success)
    {
      std::array<char, 512> log{};
      gl.GetProgramInfoLog(state->program, log.size(), nullptr, log.data());
      throw std::runtime_error(std::string("shader link failed: ") + log.data());
    }
    gl.UseProgram(state->program);
    gl.Uniform1i(gl.GetUniformLocation(state->program, "colourTexture"), 0);
    state->mvp = gl.GetUniformLocation(state->program, "mvp");
    state->model = gl.GetUniformLocation(state->program, "model");
    state->tint = gl.GetUniformLocation(state->program, "tint");
    state->highlighted = gl.GetUniformLocation(state->program, "highlighted");
  }
  catch (...)
  {
    gl.DeleteShader(vertex);
    gl.DeleteShader(fragment);
    gl.DeleteProgram(state->program);
    throw;
  }
  gl.DeleteShader(vertex);
  gl.DeleteShader(fragment);
  m_state = std::move(state);
}

void Renderer::Destroy()
{
  if (m_state)
  {
    m_state->DeleteMeshes(m_state->meshes);
    m_state->gl.UseProgram(0);
    m_state->gl.DeleteProgram(m_state->program);
  }
  Abandon();
}

void Renderer::Abandon()
{
  m_state.reset();
}

void Renderer::Upload(const Scene& scene)
{
  auto& state = *m_state;
  auto& gl = state.gl;
  std::vector<State::Mesh> meshes;
  meshes.reserve(scene.size());
  try
  {
    for (const auto& object : scene)
    {
      auto& mesh = meshes.emplace_back();
      mesh.elements = static_cast<Int>(object.indices.size());
      gl.GenVertexArrays(1, &mesh.vao);
      gl.GenBuffers(1, &mesh.vbo);
      gl.GenBuffers(1, &mesh.ibo);
      gl.GenTextures(1, &mesh.texture);
      if (!(mesh.vao && mesh.vbo && mesh.ibo && mesh.texture))
        throw std::runtime_error("GL object allocation failed");
      gl.BindVertexArray(mesh.vao);
      gl.BindBuffer(ArrayBuffer, mesh.vbo);
      gl.BufferData(ArrayBuffer, object.vertices.size() * sizeof(Vertex), object.vertices.data(),
                    StaticDraw);
      gl.BindBuffer(ElementArray, mesh.ibo);
      gl.BufferData(ElementArray, object.indices.size() * sizeof(std::uint32_t),
                    object.indices.data(), StaticDraw);
      gl.EnableVertexAttribArray(0);
      gl.EnableVertexAttribArray(1);
      gl.EnableVertexAttribArray(2);
      gl.VertexAttribPointer(0, 3, Float, 0, sizeof(Vertex), nullptr);
      gl.VertexAttribPointer(1, 3, Float, 0, sizeof(Vertex),
                             reinterpret_cast<const void*>(offsetof(Vertex, normal)));
      gl.VertexAttribPointer(2, 2, Float, 0, sizeof(Vertex),
                             reinterpret_cast<const void*>(offsetof(Vertex, uv)));
      gl.ActiveTexture(Texture0);
      gl.BindTexture(Texture2D, mesh.texture);
      gl.TexParameteri(Texture2D, MagFilter, Linear);
      gl.TexParameteri(Texture2D, MinFilter, Linear);
      gl.TexParameteri(Texture2D, WrapS, Clamp);
      gl.TexParameteri(Texture2D, WrapT, Clamp);
      gl.TexImage2D(Texture2D, 0, Rgba8, object.texture.width, object.texture.height, 0, Rgba,
                    UnsignedByte, object.texture.pixels.data());
      if (gl.GetError() != 0)
        throw std::runtime_error("GL mesh or texture upload failed");
    }
  }
  catch (...)
  {
    state.DeleteMeshes(meshes);
    throw;
  }
  state.DeleteMeshes(state.meshes);
  state.meshes = std::move(meshes);
}

void Renderer::Draw(unsigned framebuffer, unsigned width, unsigned height, const Scene& scene,
                    const Vec3& camera, float yaw, std::size_t selected)
{
  auto& state = *m_state;
  auto& gl = state.gl;
  if (framebuffer == 0 || scene.size() != state.meshes.size())
    throw std::runtime_error("invalid target or scene state");
  gl.BindFramebuffer(Framebuffer, framebuffer);
  if (state.verifiedFramebuffer != framebuffer)
  {
    Int depth = 0;
    if (gl.CheckFramebufferStatus(Framebuffer) != FramebufferComplete)
      throw std::runtime_error("RetroPlayer framebuffer is incomplete");
    gl.GetFramebufferAttachmentParameteriv(Framebuffer, DepthAttachment, AttachmentDepthSize, &depth);
    if (depth < 16)
      throw std::runtime_error("RetroPlayer target has no depth buffer");
    state.verifiedFramebuffer = framebuffer;
  }
  gl.Viewport(0, 0, width, height);
  gl.Enable(DepthTest);
  gl.DepthFunc(Less);
  gl.ClearColor(0.026f, 0.043f, 0.074f, 1.0f);
  gl.Clear(ColorBufferBit | DepthBufferBit);
  gl.UseProgram(state.program);
  gl.ActiveTexture(Texture0);
  const auto vp = Multiply(Perspective(static_cast<float>(width) / height),
                           Multiply(Rotation(0, -yaw), Translation(-camera[0], -camera[1], -camera[2])));
  for (std::size_t i = 0; i < scene.size(); ++i)
  {
    const auto& object = scene[i];
    const auto& mesh = state.meshes[i];
    const auto& offset = object.offset;
    const auto model = Multiply(Translation(offset[0], offset[1], offset[2]),
                                Multiply(object.transform, Rotation(0, object.yaw)));
    const auto mvp = Multiply(vp, model);
    gl.UniformMatrix4fv(state.mvp, 1, 0, mvp.data());
    gl.UniformMatrix4fv(state.model, 1, 0, model.data());
    gl.Uniform4fv(state.tint, 1, object.color.data());
    gl.Uniform1f(state.highlighted, i == selected ? 1.0f : 0.0f);
    gl.BindVertexArray(mesh.vao);
    gl.BindTexture(Texture2D, mesh.texture);
    gl.DrawElements(Triangles, mesh.elements, UnsignedInt, nullptr);
  }
  gl.BindVertexArray(0);
}

const std::string& Renderer::Info() const
{
  return m_state->info;
}
}
