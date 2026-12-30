---
tags: [skill-creator]
max_turns: 80
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Turn this into proper documentation for users, as a PDF, for my e-reader, as a website and for GitHub, with a quick start guide. tidybox is a command line tool that sorts a downloads folder. Install: pipx install tidybox. 'tidybox preview ~/Downloads' lists what would move, 'tidybox run ~/Downloads' moves files into Pictures, Documents, Archives and Other, 'tidybox undo' reverses the last run. Settings are in ~/.config/tidybox.toml: keep_days (standard 7, newer files stay) and ignore (list of patterns). No more questions please, just build it.
