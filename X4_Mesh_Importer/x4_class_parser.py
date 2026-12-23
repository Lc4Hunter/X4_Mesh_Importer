import xml.etree.ElementTree as ET
import os
import re


def _infer_diff_class(root, filepath=""):
    fname = os.path.basename(filepath).lower() if filepath else ""
    if fname == "galaxy.xml":
        return "galaxy"

    for elem in root.findall(".//connection"):
        ref = (elem.get("ref") or "").lower().strip()
        if ref in ("clusters", "destination"):
            return "galaxy"
        if ref in ("sectors", "sechighways"):
            return "cluster"
        if ref in ("zones", "zonehighways"):
            return "sector"
        if ref == "gates":
            return "zone"

    for macro_el in root.findall(".//macro"):
        m_cls = (macro_el.get("class") or "").lower().strip()
        if m_cls:
            return m_cls

    for comp_el in root.findall(".//component"):
        c_cls = (comp_el.get("class") or "").lower().strip()
        if c_cls:
            return c_cls

    for op in root:
        sel = (op.get("sel") or "").lower()
        if "xu_ep2_universe" in sel or "@class='galaxy'" in sel or '@class="galaxy"' in sel:
            return "galaxy"
        if "_sector" in sel or "@class='sector'" in sel or '@class="sector"' in sel:
            return "sector"
        if "cluster_" in sel or "@class='cluster'" in sel or '@class="cluster"' in sel:
            return "cluster"

    return None


def get_macro_data(filepath):
    try:
        tree = ET.parse(filepath)
        root = tree.getroot()
        tag = root.tag.lower()

        if tag in ("macros", "macro"):
            macro_node = root if tag == "macro" else root.find(".//macro")
            if macro_node is not None:
                return {
                    "class": (macro_node.attrib.get("class") or "").lower().strip(),
                    "name": macro_node.attrib.get("name", "Galaxy"),
                }

        if tag in ("components", "component"):
            comp_node = root if tag == "component" else root.find(".//component")
            if comp_node is not None:
                return {
                    "class": (comp_node.attrib.get("class") or "").lower().strip(),
                    "name": comp_node.attrib.get("name", "Component"),
                }

        if tag == "diff":
            macro_name = "Galaxy"
            for op in root:
                sel_path = op.attrib.get("sel", "")
                match = re.search(r"@name=['\"]([^'\"]+)['\"]", sel_path)
                if match:
                    macro_name = match.group(1)
                    break
            inferred_cls = _infer_diff_class(root, filepath=filepath)
            return {"class": inferred_cls, "name": macro_name}

    except Exception as e:
        print(f"Error parsing Macro Data: {e}")

    return {"class": None, "name": "Galaxy"}
