"""ხაზოვანი SVG ხატულები ემოჯის ნაცვლად. ფერი CSS-ის color-იდან მოდის (stroke="currentColor").

გამოყენება: icon("wallet") → <svg class="ag-ico">…</svg>. ახალი ხატულა: ICONS-ში ერთი ხაზი.

ხატულები Lucide-დან (https://lucide.dev), ISC License, Copyright (c) for portions of Lucide are held by
Cole Bemis 2013-2022 as part of Feather (MIT). All other copyright (c) for Lucide are held by Lucide
Contributors 2022. Permission to use, copy, modify, and/or distribute this software for any purpose with or
without fee is hereby granted, provided that the above copyright notice and this permission notice appear in
all copies. THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES.
"""

_SHIELD = ("M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 "
           "6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z")
_P = '<path d="{}"/>'.format

ICONS = {
    "shield": _P(_SHIELD),
    "shield-check": _P(_SHIELD) + _P("m9 12 2 2 4-4"),
    "shield-alert": _P(_SHIELD) + _P("M12 8v4") + _P("M12 16h.01"),
    "card": '<rect width="20" height="14" x="2" y="5" rx="2"/>' + _P("M2 10h20"),
    "wallet": _P("M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2"
                 "a1 1 0 0 0-1-1") + _P("M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"),
    "check": '<circle cx="12" cy="12" r="10"/>' + _P("m9 12 2 2 4-4"),
    "badge-check": _P("M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 "
                      "4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76Z")
                   + _P("m9 12 2 2 4-4"),
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2"/>' + _P("M7 11V7a5 5 0 0 1 10 0v4"),
    "eye-off": _P("M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49")
               + _P("M14.084 14.158a3 3 0 0 1-4.242-4.242")
               + _P("M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143")
               + _P("m2 2 20 20"),
    "pin": _P("M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0")
           + '<circle cx="12" cy="10" r="3"/>',
    "alert": _P("m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3") + _P("M12 9v4")
             + _P("M12 17h.01"),
    "user-check": _P("M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2") + '<circle cx="9" cy="7" r="4"/>'
                  + _P("m16 11 2 2 4-4"),
    "users": _P("M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2") + '<circle cx="9" cy="7" r="4"/>'
             + _P("M22 21v-2a4 4 0 0 0-3-3.87") + _P("M16 3.13a4 4 0 0 1 0 7.75"),
    "tag": _P("M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 "
              "2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z") + '<circle cx="7.5" cy="7.5" r=".5"/>',
    "list": "".join(_P(d) for d in ("M3 6h.01", "M3 12h.01", "M3 18h.01", "M8 6h13", "M8 12h13", "M8 18h13")),
    "target": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    "calendar": '<rect width="18" height="18" x="3" y="4" rx="2"/>' + _P("M16 2v4") + _P("M8 2v4") + _P("M3 10h18"),
    "bot": _P("M12 8V4H8") + '<rect width="16" height="12" x="4" y="8" rx="2"/>' + _P("M2 14h2") + _P("M20 14h2")
           + _P("M15 13v2") + _P("M9 13v2"),
    "archive": '<rect width="20" height="5" x="2" y="3" rx="1"/>' + _P("M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8")
               + _P("M10 12h4"),
    "store": _P("m2 7 4.41-4.41A2 2 0 0 1 7.83 2h8.34a2 2 0 0 1 1.42.59L22 7")
             + _P("M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8") + _P("M15 22v-4a2 2 0 0 0-2-2h-2a2 2 0 0 0-2 2v4")
             + _P("M2 7h20") + _P("M22 7v3a2 2 0 0 1-2 2a2.7 2.7 0 0 1-1.59-.63.7.7 0 0 0-.82 0A2.7 2.7 0 0 1 16 12"
                                  "a2.7 2.7 0 0 1-1.59-.63.7.7 0 0 0-.82 0A2.7 2.7 0 0 1 12 12a2.7 2.7 0 0 1-1.59-.63"
                                  ".7.7 0 0 0-.82 0A2.7 2.7 0 0 1 8 12a2.7 2.7 0 0 1-1.59-.63.7.7 0 0 0-.82 0"
                                  "A2.7 2.7 0 0 1 4 12a2 2 0 0 1-2-2V7"),
}


def icon(name: str, cls: str = "") -> str:
    return (f'<svg class="ag-ico {cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')
