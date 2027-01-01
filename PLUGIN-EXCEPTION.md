# Lyemna Plugin Exception, version 1.0

SPDX identifier: `LicenseRef-Lyemna-Plugin-Exception`
(used as `GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception`)

Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche

The Lyemna Controller is free software: you can redistribute it and/or
modify it under the terms of the GNU General Public License as published
by the Free Software Foundation, either version 2 of the License, or (at
your option) any later version (see `LICENSE`). This file is an
additional permission under that license.

## The exception

1. **Definitions.**
   - "The Controller" is the Lyemna Controller software in this
     repository, whose files carry the identifier
     `GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception`.
   - "The Plugin Interface" is the way the Controller loads and talks to
     plugins: the `plugin.json` manifest, the plugin's entry file, and
     the objects the Controller hands to the plugin (the `context`
     object and the APIs reached through it), as documented in
     `docs/plugins.md`.
   - "A Plugin" is a work that is loaded by the Controller only through
     the Plugin Interface and contains no part of the Controller's own
     source code (beyond the names and short snippets needed to use the
     Plugin Interface).

2. **Permission.** As a special exception, the copyright holders of the
   Controller give you permission to create, use, distribute and sell a
   Plugin under terms of your choice, including closed-source and paid
   terms, even though the Plugin runs together with the Controller in
   the same process. A Plugin does not have to be licensed under the GNU
   General Public License only because it is loaded by the Controller
   through the Plugin Interface.

3. **Limits.**
   - This exception covers only the copyright of the Controller's
     copyright holders. It gives no permission for other software,
     including LinuxCNC, its Python modules (`linuxcnc`, `hal`, `gcode`)
     and the vendored `third_party/rs274` code, which stay under their
     own licenses. A Plugin that uses such software directly must follow
     that software's license.
   - The Controller itself, and every modified version of it, stays
     under the GNU General Public License. A Plugin that copies code
     from the Controller, or a modified Controller distributed together
     with a Plugin as one program, is not covered by this exception.

4. **Modified versions.** If you modify the Controller, you may extend
   this exception to your version, but you are not obliged to. If you
   do not wish to, delete this exception from your version and change
   the SPDX identifiers to `GPL-2.0-or-later`.
