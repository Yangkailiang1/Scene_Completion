PATHS = ["authentication", "vertical", "horizontal", "misuse"]
ISOLATED_OPS = {"R.R_detail", "U", "D", "Bind"}
MISUSE = {
    "no_change": {"U"},
    "confirm_action": {"D", "Publish", "Offline", "Unbind", "HighRisk"},
    "unsaved_exit": {"C", "U"},
}
