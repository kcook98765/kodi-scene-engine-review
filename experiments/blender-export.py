# SPDX-License-Identifier: GPL-2.0-or-later
"""Export an original, textured fixture with Blender's built-in glTF exporter."""
from math import radians
from pathlib import Path
import sys

import bpy


def material(name, light, dark):
    image = bpy.data.images.new(name + '_pattern', width=16, height=16, alpha=False)
    pixels = [channel for y in range(16) for x in range(16)
              for channel in (light if (x // 4 + y // 4) % 2 else dark)]
    image.pixels.foreach_set(pixels)
    image.update()
    image.pack()
    surface = bpy.data.materials.new(name)
    surface.use_nodes = True
    nodes = surface.node_tree.nodes
    base = nodes.get('Principled BSDF')
    base.inputs['Metallic'].default_value = 0
    base.inputs['Roughness'].default_value = 0.75
    texture = nodes.new('ShaderNodeTexImage')
    texture.image = image
    surface.node_tree.links.new(texture.outputs['Color'], base.inputs['Base Color'])
    return surface


def export(target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(size=1.7, location=(-1.15, 0, 0))
    cube = bpy.context.object
    cube.name = 'Amber_Cube'
    cube.rotation_euler = (radians(18), radians(23), radians(10))
    cube.data.materials.append(material('Amber', (1, 0.62, 0.15, 1), (0.38, 0.12, 0.02, 1)))

    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1, location=(1.2, 0, 0), calc_uvs=True)
    sphere = bpy.context.object
    sphere.name = 'Blue_Sphere'
    sphere.scale = (0.85, 0.85, 1.15)
    sphere.data.materials.append(material('Blue', (0.35, 0.78, 1, 1), (0.03, 0.26, 0.46, 1)))

    status = bpy.ops.export_scene.gltf(filepath=str(target), export_format='GLB', export_animations=False)
    if status != {'FINISHED'} or not target.is_file():
        raise RuntimeError('Blender GLB export did not finish')


export(Path(sys.argv[sys.argv.index('--') + 1]).resolve())
