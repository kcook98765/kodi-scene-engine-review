// SPDX-License-Identifier: GPL-2.0-or-later
#include "scene.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <stdexcept>
#include <string_view>

#define CGLTF_IMPLEMENTATION
#include "cgltf.h"
#define STBI_NO_STDIO
#define STBI_ONLY_PNG
#define STBI_ONLY_JPEG
#define STBI_MAX_DIMENSIONS 1024
#define STB_IMAGE_IMPLEMENTATION
#include "stb_image.h"

namespace kse
{
namespace
{
constexpr std::size_t MaxVertices = 32768;
constexpr std::size_t MaxIndices = 98304;
constexpr std::size_t MaxScenePixels = 4 * 1024 * 1024;

void Require(bool ok, const char* error)
{
  if (!ok)
    throw std::runtime_error(error);
}

bool Finite(float value)
{
  return std::isfinite(value) && std::abs(value) <= 1000.0f;
}

void* Allocate(void* user, cgltf_size size)
{
  auto& budget = *static_cast<std::size_t*>(user);
  if (size > budget)
    return nullptr;
  budget -= size;
  return std::malloc(size);
}

void Free(void*, void* pointer)
{
  std::free(pointer);
}

std::vector<std::uint8_t> DecodeData(std::string_view uri, std::string_view prefix,
                                     std::size_t limit)
{
  constexpr std::string_view alphabet =
      "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  Require(uri.starts_with(prefix), "resource must be embedded as a supported data URI");
  uri.remove_prefix(prefix.size());
  Require(!uri.empty() && uri.size() % 4 == 0 && uri.size() / 4 <= (limit + 2) / 3,
          "invalid embedded resource length");
  std::vector<std::uint8_t> bytes;
  bytes.reserve(uri.size() / 4 * 3);
  for (std::size_t i = 0; i < uri.size(); i += 4)
  {
    std::uint32_t group = 0;
    unsigned padding = 0;
    for (unsigned j = 0; j < 4; ++j)
    {
      group <<= 6;
      if (uri[i + j] == '=')
      {
        Require(i + 4 == uri.size() && j >= 2, "invalid base64 padding");
        ++padding;
        continue;
      }
      const auto symbol = alphabet.find(uri[i + j]);
      Require(padding == 0 && symbol != std::string_view::npos, "invalid base64 symbol");
      group |= static_cast<std::uint32_t>(symbol);
    }
    Require((padding != 2 || (group & 0xffffU) == 0) &&
            (padding != 1 || (group & 0xffU) == 0), "invalid base64 padding bits");
    for (unsigned j = 0; j < 3 - padding; ++j)
      bytes.push_back(static_cast<std::uint8_t>(group >> (16 - 8 * j)));
  }
  Require(bytes.size() <= limit, "embedded resource exceeds budget");
  return bytes;
}

bool Fits(std::size_t offset, std::size_t length, std::size_t limit)
{
  return offset <= limit && length <= limit - offset;
}

void ValidateAccessors(const cgltf_data& data)
{
  Require(data.buffer_views_count <= 128 && data.accessors_count <= 128,
          "too many buffer views or accessors");
  for (std::size_t i = 0; i < data.buffer_views_count; ++i)
  {
    const auto& view = data.buffer_views[i];
    Require(view.buffer == data.buffers && !view.has_meshopt_compression &&
            Fits(view.offset, view.size, view.buffer->size) &&
            (view.stride == 0 || (view.stride >= 4 && view.stride <= 252 && view.stride % 4 == 0)),
            "invalid buffer view");
  }
  for (std::size_t i = 0; i < data.accessors_count; ++i)
  {
    const auto& accessor = data.accessors[i];
    const auto element = cgltf_calc_size(accessor.type, accessor.component_type);
    const auto component = cgltf_component_size(accessor.component_type);
    const auto* view = accessor.buffer_view;
    Require(view && !accessor.is_sparse && element != 0 && component != 0 &&
            accessor.count > 0 && accessor.count <= MaxIndices &&
            accessor.stride >= element && accessor.stride <= 252 &&
            accessor.stride % component == 0 &&
            Fits(accessor.offset, (accessor.count - 1) * accessor.stride + element, view->size) &&
            (view->offset + accessor.offset) % component == 0,
            "invalid accessor bounds or alignment");
  }
}

const cgltf_accessor& Attribute(const cgltf_primitive& primitive, cgltf_attribute_type type,
                                cgltf_type shape)
{
  const cgltf_accessor* value = cgltf_find_accessor(&primitive, type, 0);
  Require(value && value->type == shape && value->component_type == cgltf_component_type_r_32f &&
          !value->normalized && value->count <= MaxVertices, "unsupported vertex attribute");
  return *value;
}

Image ReadTexture(const cgltf_image& image)
{
  if (image.buffer_view)
  {
    Require(!image.uri, "image contains multiple sources");
    auto view = image.buffer_view;
    auto data = static_cast<const std::uint8_t*>(view->buffer->data);
    return DecodeImage({data + view->offset, view->size});
  }
  Require(image.uri, "image source missing");
  const std::string_view uri(image.uri);
  const auto prefix = uri.starts_with("data:image/png;") ? "data:image/png;base64," :
                                                            "data:image/jpeg;base64,";
  return DecodeImage(DecodeData(uri, prefix, MaxImageBytes));
}
}

bool ValidName(std::string_view name)
{
  return !name.empty() && name.size() <= 32 &&
         std::all_of(name.begin(), name.end(), [](char c) {
           return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                  (c >= '0' && c <= '9') || c == '_' || c == '-';
         });
}

Image DecodeImage(std::span<const std::uint8_t> bytes)
{
  Require(!bytes.empty() && bytes.size() <= MaxImageBytes, "image exceeds encoded budget");
  int width = 0, height = 0, channels = 0;
  const auto length = static_cast<int>(bytes.size());
  Require(stbi_info_from_memory(bytes.data(), length, &width, &height, &channels) &&
          width > 0 && height > 0 && width <= 1024 && height <= 1024,
          "image must be a PNG or JPEG up to 1024 by 1024");
  const int expectedWidth = width, expectedHeight = height;
  std::unique_ptr<stbi_uc, decltype(&stbi_image_free)> decoded(
      stbi_load_from_memory(bytes.data(), length, &width, &height, &channels, 4), stbi_image_free);
  Require(decoded && width == expectedWidth && height == expectedHeight, "image decode failed");
  return {width, height, {decoded.get(), decoded.get() + std::size_t(width) * height * 4}};
}

Scene LoadScene(std::span<const std::uint8_t> bytes)
{
  Require(!bytes.empty() && bytes.size() <= MaxSceneBytes, "scene exceeds encoded budget");
  std::size_t budget = 24 * 1024 * 1024;
  cgltf_options options{};
  options.memory = {Allocate, Free, &budget};
  cgltf_data* raw = nullptr;
  Require(cgltf_parse(&options, bytes.data(), bytes.size(), &raw) == cgltf_result_success,
          "failed to parse glTF 2.0");
  std::vector<std::uint8_t> embedded;
  std::unique_ptr<cgltf_data, decltype(&cgltf_free)> data(raw, cgltf_free);
  Require(data->asset.version && std::string_view(data->asset.version) == "2.0" &&
          data->buffers_count == 1 && data->buffers[0].size <= MaxSceneBytes &&
          data->nodes_count <= MaxObjects && data->meshes_count <= MaxObjects &&
          data->images_count <= MaxObjects && data->textures_count <= MaxObjects &&
          data->materials_count <= MaxObjects && data->scenes_count == 1 &&
          data->extensions_required_count == 0 && data->extensions_used_count == 0 &&
          data->skins_count == 0 && data->animations_count == 0,
          "unsupported scene structure");
  auto& buffer = data->buffers[0];
  if (buffer.uri)
  {
    embedded = DecodeData(buffer.uri, "data:application/octet-stream;base64,", MaxSceneBytes);
    Require(embedded.size() == buffer.size, "buffer length mismatch");
    buffer.data = embedded.data();
  }
  else
  {
    Require(data->file_type == cgltf_file_type_glb && data->bin && buffer.size <= data->bin_size,
            "GLB buffer missing or too short");
    buffer.data = const_cast<void*>(data->bin);
  }
  ValidateAccessors(*data);
  auto& scene = data->scenes[0];
  Require(scene.nodes_count > 0 && scene.nodes_count <= MaxObjects, "scene root count invalid");
  for (std::size_t i = 0; i < data->nodes_count; ++i)
    Require(data->nodes[i].children_count == 0, "scene must contain flat mesh nodes");
  Require(cgltf_validate(data.get()) == cgltf_result_success, "invalid glTF data");

  Scene result;
  std::size_t vertices = 0, indices = 0, pixels = 0;
  for (std::size_t i = 0; i < scene.nodes_count; ++i)
  {
    auto& node = *scene.nodes[i];
    Require(node.name && ValidName(node.name) && node.mesh && !node.skin &&
            node.mesh->primitives_count == 1, "node must be named and have one mesh primitive");
    Require(std::none_of(result.begin(), result.end(), [&](const Object& other) {
              return other.name == node.name;
            }), "duplicate object name");
    const auto& primitive = node.mesh->primitives[0];
    Require(primitive.type == cgltf_primitive_type_triangles && primitive.indices &&
            !primitive.has_draco_mesh_compression && primitive.targets_count == 0,
            "only indexed triangles are supported");
    auto& object = result.emplace_back();
    object.name = node.name;
    cgltf_node_transform_local(&node, object.transform.data());
    Require(std::all_of(object.transform.begin(), object.transform.end(), Finite),
            "node transform exceeds numeric bounds");
    const auto& pos = Attribute(primitive, cgltf_attribute_type_position, cgltf_type_vec3);
    const auto& normal = Attribute(primitive, cgltf_attribute_type_normal, cgltf_type_vec3);
    const auto& uv = Attribute(primitive, cgltf_attribute_type_texcoord, cgltf_type_vec2);
    const auto& index = *primitive.indices;
    Require(pos.count == normal.count && pos.count == uv.count &&
            index.type == cgltf_type_scalar && !index.normalized &&
            index.stride == cgltf_component_size(index.component_type) &&
            (index.component_type == cgltf_component_type_r_8u ||
             index.component_type == cgltf_component_type_r_16u ||
             index.component_type == cgltf_component_type_r_32u) && index.count % 3 == 0,
            "invalid attribute or triangle index format");
    vertices += pos.count;
    indices += index.count;
    Require(vertices <= MaxVertices && indices <= MaxIndices, "scene geometry budget exceeded");
    object.vertices.resize(pos.count);
    for (std::size_t n = 0; n < pos.count; ++n)
    {
      auto& vertex = object.vertices[n];
      Require(cgltf_accessor_read_float(&pos, n, vertex.position.data(), 3) &&
              cgltf_accessor_read_float(&normal, n, vertex.normal.data(), 3) &&
              cgltf_accessor_read_float(&uv, n, vertex.uv.data(), 2) &&
              std::all_of(vertex.position.begin(), vertex.position.end(), Finite) &&
              std::all_of(vertex.normal.begin(), vertex.normal.end(), Finite) &&
              std::all_of(vertex.uv.begin(), vertex.uv.end(), Finite), "invalid vertex data");
    }
    object.indices.reserve(index.count);
    for (std::size_t n = 0; n < index.count; ++n)
    {
      const auto value = cgltf_accessor_read_index(&index, n);
      Require(value < pos.count, "index outside vertex range");
      object.indices.push_back(static_cast<std::uint32_t>(value));
    }
    if (const auto* material = primitive.material)
    {
      Require(material->alpha_mode == cgltf_alpha_mode_opaque,
              "only opaque materials are supported");
      const auto& pbr = material->pbr_metallic_roughness;
      std::copy_n(pbr.base_color_factor, 4, object.color.begin());
      Require(std::all_of(object.color.begin(), object.color.end(), [](float value) {
                return value >= 0 && value <= 1;
              }), "invalid base colour");
      const auto& view = pbr.base_color_texture;
      if (view.texture)
      {
        Require(view.texcoord == 0 && !view.has_transform && view.texture->image,
                "unsupported texture configuration");
        object.texture = ReadTexture(*view.texture->image);
        pixels += std::size_t(object.texture.width) * object.texture.height;
        Require(pixels <= MaxScenePixels, "scene texture budget exceeded");
      }
    }
  }
  Require(std::any_of(result.begin(), result.end(), [](const Object& object) {
            return !object.name.starts_with("decor_");
          }), "scene needs at least one selectable object");
  return result;
}

Mat4 Identity()
{
  return {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1};
}

Mat4 Multiply(const Mat4& a, const Mat4& b)
{
  Mat4 result{};
  for (int column = 0; column < 4; ++column)
    for (int row = 0; row < 4; ++row)
      for (int i = 0; i < 4; ++i)
        result[column * 4 + row] += a[i * 4 + row] * b[column * 4 + i];
  return result;
}

Mat4 Translation(float x, float y, float z)
{
  auto result = Identity();
  result[12] = x;
  result[13] = y;
  result[14] = z;
  return result;
}

Mat4 Rotation(float pitch, float yaw)
{
  const float cp = std::cos(pitch), sp = std::sin(pitch);
  const float cy = std::cos(yaw), sy = std::sin(yaw);
  const Mat4 x{1, 0, 0, 0, 0, cp, sp, 0, 0, -sp, cp, 0, 0, 0, 0, 1};
  const Mat4 y{cy, 0, -sy, 0, 0, 1, 0, 0, sy, 0, cy, 0, 0, 0, 0, 1};
  return Multiply(y, x);
}

Mat4 Perspective(float aspect)
{
  constexpr float near = 0.1f, far = 100.0f, scale = 1.7320508f;
  return {scale / aspect, 0, 0, 0, 0, scale, 0, 0, 0, 0, (far + near) / (near - far), -1,
          0, 0, 2 * far * near / (near - far), 0};
}

Scene MakeDiagnosticScene(bool triangle)
{
  Object object;
  object.name = triangle ? "triangle" : "cube";
  object.transform = Identity();
  object.texture = {2, 2, {245, 184, 66, 255, 13, 85, 111, 255,
                           13, 85, 111, 255, 245, 184, 66, 255}};
  if (triangle)
  {
    object.vertices = {{{-1, -0.75f, 0}, {0, 0, 1}, {0, 1}},
                       {{1, -0.75f, 0}, {0, 0, 1}, {1, 1}},
                       {{0, 1, 0}, {0, 0, 1}, {0.5f, 0}}};
    object.indices = {0, 1, 2};
    return {std::move(object)};
  }
  constexpr std::array<Vec3, 8> corners{{{-1,-1,-1}, {1,-1,-1}, {1,1,-1}, {-1,1,-1},
                                          {-1,-1,1}, {1,-1,1}, {1,1,1}, {-1,1,1}}};
  constexpr int faces[][4]{{4,5,6,7}, {1,0,3,2}, {0,4,7,3}, {5,1,2,6}, {3,7,6,2}, {0,1,5,4}};
  constexpr Vec3 normals[]{{0,0,1}, {0,0,-1}, {-1,0,0}, {1,0,0}, {0,1,0}, {0,-1,0}};
  constexpr std::array<float, 2> uv[]{{0,1}, {1,1}, {1,0}, {0,0}};
  for (unsigned face = 0; face < 6; ++face)
  {
    for (unsigned corner = 0; corner < 4; ++corner)
      object.vertices.push_back({corners[faces[face][corner]], normals[face], uv[corner]});
    for (unsigned index : {0U, 1U, 2U, 0U, 2U, 3U})
      object.indices.push_back(face * 4 + index);
  }
  return {std::move(object)};
}
}
