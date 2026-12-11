# Kodi Scene Engine (experimental)

A proof of concept for one native Kodi Game add-on that renders interactive
glTF scenes inside RetroPlayer, with a small SDK for independently authored
Python add-ons. No modified Kodi build, external renderer or AI service is
needed at runtime.

- **Scene Playground** demonstrates movement, position and heading in Python,
  nearby points of interest, and object selection.
- **Virtual Cinema Gallery** populates a scene with posters from Kodi's library
  and returns the selected movie to Python.

The current implementation was built and tested with AI assistance. This
source snapshot is for technical discussion, not a release or a submission
to Team Kodi. Only stock Piers RC2 on Linux x86-64 Wayland was qualified.
No binaries or installer ZIPs are provided here. The authored scene source
is available for review; the add-on ZIPs do not bundle scenes and the
default download origin is unset.

**Start here:** [Questions for Kodi maintainers](REVIEW.md) ·
[Architecture](ARCHITECTURE.md) · [Verified results and screenshot](QUALIFICATION.md)

[Build from source](BUILDING.md) · [Python developer guide](DEVELOPER-GUIDE.md) ·
[Security model](SECURITY.md) · [License](LICENSE.txt) · [Asset provenance](ASSETS.md)
