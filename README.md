![X4 Mesh Importer](assets/X4_Banner_1300x372.png)

# X4 Mesh Importer (X4 Foundation Tools)

Integrated Blender add-on (**Blender 3.5** and **Blender 4.2 LTS**) for importing, editing, and exporting *X4: Foundations* assets—covering components, recreated X4 shaders, Multimats, vertex AO/Dirt baking, Jolt collision hulls, direct mod deployment, XRef/`<diff>` patching, and Universe scenes.

---

## Downloads (Version 4.0)

* **Add-on Package (Blender 3.5 & 4.2 LTS):** [**X4_Mesh_Importer.zip**](https://github.com/Lc4Hunter/X4_Mesh_Importer/releases/download/v4.0.0/X4_Mesh_Importer.zip)
* **Optional – Offline Manual & Tutorial (Single HTML File):** [**X4_Foundation_Tools_Manual.html**](https://github.com/Lc4Hunter/X4_Mesh_Importer/releases/download/v4.0.0/X4_Foundation_Tools_Manual.html) *(self-contained single-file manual with all Blender panel screenshots, step-by-step workflows, Light/Dark mode, and topic filter)*
* **All Releases & Changelog:** [**GitHub Releases**](https://github.com/Lc4Hunter/X4_Mesh_Importer/releases)

> **Important:** Download **`X4_Mesh_Importer.zip`** from the Release link above and install that `.zip` directly in Blender. Do **not** use GitHub's *Code -> Download ZIP* button, as Blender requires the `X4_Mesh_Importer` folder directly at the root of the archive.

---

## Requirements

* **Official Egosoft X4 Modding Tools (Required):** This add-on requires Egosoft's official **X4 Modding Tools** (including the Blender **EgoTools** add-on/extension, `XUConverter.exe`, and the X4 Catalog Tool) as well as unpacked X4 game files.
* **Blender Compatibility:** Developed and tested for **Blender 3.5** and **Blender 4.2 LTS**. Older or newer Blender versions are not supported because Egosoft's official X4 Modding Tools are only released for these two versions. Once Egosoft releases updated Modding Tools for newer Blender versions, this add-on will be updated accordingly.

---

## Installation

1. Open **Blender 3.5** or **Blender 4.2 LTS** and go to **Edit -> Preferences -> Add-ons**.
2. Click **Install...** (Blender 3.5) or **Add-ons Settings (▾) -> Install from Disk...** (Blender 4.2) and select **`X4_Mesh_Importer.zip`**.
3. Enable **Import-Export: X4 Foundation Tools**.
4. In the add-on preferences, set your `P1[assets]` and `P1[data]` work folders (matching EgoTools) and configure default import/export options such as **Use Better Egosoft Exporter** and **Restore Sharp Edges**.

---

## Key Features

### Meshes & Materials
* **X4 Asset Importer (`File -> Import -> X4 Component (.xml)`):** Imports complete X4 component hierarchies including meshes, LODs, wrecks, `.jcs` Jolt hulls, `.xmf` collision meshes, UV and color channels, welded *Restore Sharp Edges* normals, lights, cameras, waypoints, emitters, sound triggers, multi-state NLA part/light/UV animations (30 FPS), and linked XRefs.
* **Mod Locations & Context Sidebar Tabs:** Prioritized unpacked mod directory stack resolving assets, textures, material libraries (including `<diff>` patches), macros, components, and universe XMLs before DLCs and the base game, paired with scene-class-filtered sidebar tabs.
* **Material Tools:** Supports basic diffuse-texture import or recreated X4 shader node trees (*Create Shader Materials* / *Convert to Shader Materials*), plus live Paintmod color and pattern previews.
* **Multimat Tools:** Standalone PBR preview selector, search filter, Egosoft & custom user presets, per-face `p2multimat.p2_multimat_01` assignment, and automatic conversion of legacy non-exportable `p1.multimat` materials.
* **Vertex Data Tools & Dirt/AO Baker:** Channel extractor, Paintmod mask selection, live Hex/eyedropper vertex colorizer, and non-destructive raytraced `ao` + 3D-noise `dirt` vertex attribute generation.
* **LOD Tools, Jolt Hull Tools, Mesh Scaler & Icon Renderer:** Best-practice X4 LOD generator, native Blender convex Jolt collision hull generator (with surface-fit optimizations, symmetry, dock cutouts, and presets), automatic hierarchy + animation *Mesh Scaler*, and X4-style *Icon Renderer* (`DDS` with mipmaps, `PNG`, `TGA`).

### Export & Patching
* **Better Egosoft Exporter (Blender 3.5 & 4.2):** Replaces or toggles alongside Classic EgoTools export in `Egosoft -> Export`, running `XUConverter.exe` and deploying `.xml` / `.ani` files directly into your *Target Mod* with automatic `extensions\...` geometry paths, non-destructive `components.xml` / `macros.xml` registration, optional dummy `_macro.xml` creation, *Keep component and ani file*, and static + animated Camera export.
* **XRef Export & Diff-File Tools:** Generates clean mesh-only positional XRef XMLs and writes `<diff>` patch XMLs for target components directly from tagged scene objects (*Replace*, *Update Offset*, *Add*, *Remove*, and *Manual Removes*) without manual XML editing.

### Universe Tools *(Work in Progress)*
> *Note: The Universe Tools are currently still in development and not yet feature-complete.*

* **Galaxy Map Editor:** Interactive 3D hex-grid overlay for placing/moving Clusters, managing Sectors, auto-assigning free Mod Page/Text IDs, and exporting Galaxy mods or `<diff>` patches.
* **Cluster & Sector Authoring:** *Cluster Setup*, *Cluster Bakery* (procedural 3D spline nebulae with live HSV recoloring), *Planet Crafter*, *Star Master*, *Universe Export*, and *Sector Customizer* (Zones, Gates, `splinetube`/volume regions, and Anti-Clip Cluster Backdrops).

---

## License

Released under the [GNU General Public License v3.0](LICENSE).
