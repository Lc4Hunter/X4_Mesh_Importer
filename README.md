![X4 Mesh Importer](assets/X4_Banner_1300x372_OfficialEmblem.png)

# X4 Mesh Importer - Blender Addon

## Description

This Blender Addon makes importing and working with **X4: Foundations** meshes much easier than before. Instead of just loading raw geometry, it also reads the component XML for connections like weapons, turrets, engines, shields, lights, and animations. The goal is to give you a nearly complete scene in Blender that you can inspect, edit, and export back into your mod.

Over time, the addon has grown well beyond a simple importer and now comes with a collection of practical tools for materials, multimats, vertex colors, AO/dirt, LODs, Jolt collision hulls, scaling, preview icons, direct mod exporting, XRef/diff patching, and (still work-in-progress) universe editing.

---

## Downloads (Version 4.0)

* **Addon (Blender 3.5 & 4.2):** [**X4_Mesh_Importer.zip**](https://github.com/Lc4Hunter/X4_Mesh_Importer/releases/download/v4.0.0/X4_Mesh_Importer.zip)
* **Optional - Offline Manual & Tutorial:** [**X4_Foundation_Tools_Manual.html**](https://github.com/Lc4Hunter/X4_Mesh_Importer/releases/download/v4.0.0/X4_Foundation_Tools_Manual.html) *(single HTML file with screenshots and explanations for every panel - just download and open it in your browser)*
* **All Releases & Changelogs:** [**Releases**](https://github.com/Lc4Hunter/X4_Mesh_Importer/releases)

> **Note:** Please download **`X4_Mesh_Importer.zip`** from the link above and install that ZIP directly in Blender. Do **not** use GitHub's green *Code -> Download ZIP* button, otherwise Blender will not recognize the folder structure.

---

## Requirements

* **Blender 3.5** or **Blender 4.2 LTS**. Other Blender releases are not supported right now because Egosoft's official modding tools are only released for these two versions. This will change once Egosoft releases updated modding tools for newer Blender versions.
* **Egosoft's official X4 Modding Tools** (`EgoTools` addon/extension in Blender and `XUConverter.exe`).
* **Unpacked X4 game files** (extracted with Egosoft's Catalog Tool). I strongly recommend having a fully extracted X4 directory with all textures unpacked, otherwise texture and material loading will not work properly.

---

## Installation instructions

1. Download **`X4_Mesh_Importer.zip`** and install it in Blender via **Edit -> Preferences -> Add-ons -> Install...** (or **Install from Disk...** in Blender 4.2).
2. Enable **Import-Export: X4 Foundation Tools** in the addon list.
3. Open the addon preferences and set your work paths (matching your EgoTools setup):
   * **`P1[assets]`** is needed if you want to use Egosoft's reference system (for example to import referenced `.blend` objects like chairs or thrusters).
   * **`P1[data]`** is used as the converter work folder when using the **Better Egosoft Exporter** so converted `.xml` and `.ani` files can be moved directly into your target mod.
4. If you work on unpacked mods, you can add their folders in the **Mod locations** panel in the sidebar so assets, textures, and material libraries from your mods are checked first.

Most import checkboxes (like *Import Animations* or *Create Shader Materials*) can simply be adjusted in the file browser when importing a mesh. Your choices are saved automatically until you change them again.

---

## Main features

### Importing X4 Meshes
When you pick an X4 component XML to import (for example `ship_arg_s_fighter_01.xml`), the import basically works like this:
* Creates a temporary XML (adding wreck data as well), runs the DAE conversion via `XUConverter.exe`, and imports the result into Blender.
* Cleans up scaling, rotation, hierarchy, naming, UV channels, color channels, and sharp edges.
* Imports `.jcs` Jolt collision hulls (both legacy pre-9.0 and 9.0+ formats) as well as `.xmf` collision meshes.
* Scans X4's material libraries and loads the used textures. If *Create Shader Materials* is active, it recreates the materials using custom shader setups so models look much closer to how they appear in-game.
* Scans `.ani` files (if enabled) and recreates part, light, UV, and sound animations.
* Reads missing connections (turrets, weapons, engines, shields, lights, cameras, waypoints, emitters) from the source XML and adds the proper tags to all parts.
* Optionally links referenced objects (XRefs) when matching `.blend` files are available in `P1[assets]`.

*(A lot more happens under the hood, but that covers the main workflow.)*

### Sidebar Tools
Depending on the scene class you are working on, the addon provides extra panels in Blender's `N`-sidebar to help with daily modding work:
* **Material Tools:** Remove duplicated materials, preview paintmods (colors and patterns), and convert plain materials into shader-based X4 materials.
* **Multimat Tools:** Visual picker window with previews and presets to assign `p2_multimat` IDs per face. Legacy `p1.multimat` setups are automatically converted on import because the old workflow cannot be exported anymore.
* **Vertex Data & Dirt/AO Tools:** Select paintmod mask areas, copy or invert vertex color channels, recolor vertex layers live, or generate `ao` and `dirt` vertex colors directly in Blender.
* **LOD Tools:** Automatically create `lod1` - `lod3` meshes using X4 best-practice polygon ratios and modifiers.
* **Jolt Hull Tools:** Native Blender generator for convex `.jcs` collision hulls with X4 optimizations like tighter surface fit, symmetry support, dock cutouts, and presets.
* **Mesh Scaler:** Automatically scales meshes together with child meshes and animations so resized turrets, engines, shields, or ships can be re-exported right away.
* **Icon Renderer:** Renders uniform X4-style preview icons (`DDS` with mipmaps, `PNG`, `TGA`).

### Better Egosoft Exporter, XRef & Diff Tools
When *Use Better Egosoft Exporter* is enabled in the addon preferences, `Egosoft -> Export` gets a switch between **Better Export** and **Classic Export**:
* Exports your scene (including static and animated cameras in both Blender 3.5 and 4.2), waits for `XUConverter.exe`, moves the `.xml` and `.ani` files straight into your target mod folder, and adjusts the `<source geometry="extensions\..." />` path automatically.
* Can optionally add entries to `index\components.xml` and `index\macros.xml`, create a dummy `_macro.xml`, or keep your existing component/ani file untouched when you only want to update mesh files.
* Includes an **Export as xref** option and built-in **Diff-File Tools** so you can create an XRef file and generate `<diff>` XML patches (replace, add, remove, update offset) for a target file without writing XML edits manually.

### Universe Tools (Work in Progress)
Includes tools for viewing, editing, and exporting the **Galaxy Map**, **Clusters** (procedural nebulae, planets, suns, and stars), and **Sectors** (zones, gates, regions, and cluster backdrops). Check the optional **Offline Manual** under Downloads for screenshots and step-by-step guides.

---

## Known Issues

1. **Universe, Cluster & Sector Tools:** These tools are still in development and not feature-complete yet.
2. **Convert p1 to p2 materials:** This function in the Material Tools panel currently still has issues.
3. **Animations from older assets:** Egosoft originally created older models in 3ds Max, which handles animations differently than Blender (such as 0-frame states, which Blender does not allow). Those states are expanded to 1 frame and following states are shifted accordingly, so 100% accuracy cannot be guaranteed for every legacy animation.

---

## Shout outs

The list would be shorter if I wrote down who has *not* helped.  
Thanks to **z1p, jabis, Rothank, Land, Shuulo, cgetty** and everyone else who helped me out, tested builds, shared insights, and reported bugs.  
If I forgot one of you guys: please don't be mad at me, just let me know and I will gladly add your name to the list :)

---

## Support & Info on AI Usage

First off: I made this tool in my free time for the community, not to make money, and I will keep working on it either way.

**One important note about the usage of AI:**  
Since I am not great at Python scripting (honestly, I suck at it), I used Gemini to help me write the Python code. If you have an issue with that, fair enough - but this is not "AI slop". I did not just tell an AI to do all the work. I used it as a tool to make up for my lack of Python skills, while the actual X4 knowledge, workflows, testing, and logic behind everything come from the testers and me, along with a lot of time and trial and error.

---

## License

Released under the [GPL-3.0 License](LICENSE).
