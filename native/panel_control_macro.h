#pragma once
#include <stdexcept>
#include <string>

// Toolkit window handles (e.g. 1001) are opaque. The trail uses w2 -> 1,
// w3 -> 2 and w4 -> 3. Reject unexpected names before making any point.
inline int panel_control_instance(const std::string &name) {
    const std::string prefix = "main_dlg_w";
    if (name.compare(0, prefix.size(), prefix) != 0)
        throw std::invalid_argument("PANEL_CP_WINDOW_UNVERIFIED");
    auto suffix = name.substr(prefix.size());
    if (suffix.empty() || suffix.size() > 9 || suffix.front() == '0' ||
        suffix.find_first_not_of("0123456789") != std::string::npos)
        throw std::invalid_argument("PANEL_CP_WINDOW_UNVERIFIED");
    return std::stoi(suffix) - 1;
}

// FEAT-271 private probe. Only the rows and sets in feat271_panel_controls.trail.txt.
inline std::string panel_control_macro(int window, int sets, const std::string &pick) {
    if (window < 0 || sets < 1 || sets > 2)
        throw std::invalid_argument("PANEL_CP_UNRECORDED_SHAPE");
    const std::string dialog = "bbl_ctrl." + std::to_string(window) + ".0";
    std::string result = R"(
~ Activate `main_dlg_cur` `chkbn.bbl_ctrl.0` 1;)";
    for (int i = 0; i < sets; ++i) {
        std::string block = i == 0 ? R"(
~ Trigger `@` `PH.CtrlSetsList` `Set 1`;
~ Select `@` `PH.CtrlSetsList` 0;
~ FocusOut `@` `PH.CtrlSetsList`;
~ Trigger `@` `PH.CtrlSetsList` ``;)"
                                   : R"(
~ Trigger `@` `PH.CtrlSetsList` `Set 2`;
~ Select `@` `PH.CtrlSetsList` 1 `Set 2`;
~ FocusOut `@` `PH.CtrlSetsList`;
~ Trigger `@` `PH.CtrlSetsList` ``;)";
        block += R"(
~ Trigger `@` `PH.CtrlPtsRefsTbl` 2 `0` `ctrlptsrefsCol`;
~ FocusOut `@` `PH.CtrlSetsList`;
~ Select `@` `PH.CtrlPtsRefsTbl` 2 `0` `ctrlptsrefsCol`;
~ Trigger `@` `PH.CtrlPtsRefsTbl` 2 `` ``;)";
        block += "\n" + pick + R"(
~ Trigger `@` `PH.CtrlPtsRefsTbl` 2 `1` `ctrlptsrefsCol`;
~ Select `@` `PH.CtrlPtsRefsTbl` 2 `1` `ctrlptsrefsCol`;
~ Trigger `@` `PH.CtrlPtsRefsTbl` 2 `` ``;)";
        size_t pos;
        while ((pos = block.find('@')) != std::string::npos)
            block.replace(pos, 1, dialog);
        result += block + "\n" + pick;
    }
    return result;
}
