"""Adds "Kuroko Stills Editor" to the level editor's Tools menu. Called from the project's init_unreal.py."""
import unreal

MENU = "LevelEditor.MainMenu.Tools"
ENTRY = "KurokoStillsEditor"
COMMAND = "import stills.editor_panel as p; p.open_from_menu()"


def register():
    menus = unreal.ToolMenus.get()
    menu = menus.extend_menu(MENU)
    menu.add_section("KurokoStills", "Kuroko Stills")
    entry = unreal.ToolMenuEntry(name=ENTRY, type=unreal.MultiBlockType.MENU_ENTRY)
    entry.set_label("Kuroko Stills Editor")
    entry.set_tool_tip("Edit and export broadcast stills from a job file")
    entry.set_string_command(unreal.ToolMenuStringCommandType.PYTHON, "", COMMAND)
    menu.add_menu_entry("KurokoStills", entry)
    menus.refresh_all_widgets()
