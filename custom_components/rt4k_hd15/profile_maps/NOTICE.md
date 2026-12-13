# Settings maps

The profile editor reads these files to know where each setting lives in a
.rt4 profile. They are data, loaded at run time; profile.py contains no code
from any of them.

| File | Origin | License |
|---|---|---|
| cruller_rt4k_settings.json | Cruller, src/web/rt4k_settings.json, https://github.com/margaale/Cruller (commit 2757fce, 2026-10-11). Unmodified. | GPL-3.0 |
| webctl_overlay.json | retrotink-skill, vendor/webctl/rt4k_settings_overlay.json, https://github.com/cajunpanda/retrotink-skill (2026-11-08), converted there from RetroTINK's WebCtl profile schema. Unmodified. | GPL-3.0 |
| party_line_additions.json | Converted here from party_line/catalog.py, https://github.com/JudoChinX/party-line (2026-12-11): offsets, sizes, value names, bases and scales. | MIT (Copyright the party-line authors) |

The mask file path offset (body 0x10, 0x210 bytes) is a fact documented in
retrotink-skill's references/profile-format.md and was checked against the
1,112 profiles on RetroTINK's SD card image 1.9.6.

Any of the three files can be removed: the editor then shows only the settings
the remaining maps name, and leaves every other byte alone.
