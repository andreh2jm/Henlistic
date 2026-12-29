# Third-party notices

Solus is licensed under Apache-2.0. This file credits projects whose published
architecture and safety practices informed the rebuild. Solus source is original
unless a file header says otherwise.

## openSkydive

- Project: [ThinkFlowLab/openSkydive](https://github.com/ThinkFlowLab/openSkydive)
- Version studied: 0.3.4
- License: Apache License 2.0
- Copyright: ThinkFlowLab

Ideas taken at the architecture level (not copied as a tree): Tauri 2 desktop
shell, a Python bridge, accessibility tree plus screenshots, tray presence, and
stdio-style local control. Solus deliberately does **not** follow openSkydive's
plain-text logging of typed input.

Apache-2.0 requires preservation of copyright, patent, trademark, and
attribution notices from the source form of any Apache-licensed work that is
redistributed. The full Apache License 2.0 text is in `LICENSE`.

```
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/
```

## Freefall

- Project: [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall)
- Version studied: 0.3.1 (repository default branch at the time of the rebuild)
- License: MIT
- Copyright: Copyright (c) 2026 Freefall contributors

Ideas taken at the architecture level (not copied as a tree): a Python brain
with a planner plus a fast decision model, instant commands that skip the LLM,
change-gated screen updates, a safety gate where no answer means no, never
logging typed text, blacking out password windows, Esc-twice kill switch, and
a local MCP surface. The Windows control layer (screenshots, UI Automation,
SendInput, window list/focus) follows the same *responsibilities* as Freefall
`clients/windows`, rewritten for Solus.

MIT License

```
MIT License

Copyright (c) 2026 Freefall contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Runtime libraries

Solus depends on Tauri, the `windows` crate, `keyring`, and other crates and
npm packages under their own licenses. Those licenses ship with the packages
resolved by Cargo and npm.
