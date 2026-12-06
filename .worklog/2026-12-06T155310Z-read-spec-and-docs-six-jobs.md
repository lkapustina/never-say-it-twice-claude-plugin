# Read the spec and docs, listed the six jobs

**Their words:**

> Read README.md and CLAUDE.md in this repo, then the plugin, hooks and memory docs linked from the README. Don't change any files yet. Give me a short list: what the plugin has to do for each of the six jobs, and which Claude Code features you would use for each.

**What I did:**

- I read `README.md` and `CLAUDE.md`, and the kit files: `solution/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.claude/settings.json`, `.worklog/README.md`, `try-plugin` and `check`.
- Five helper agents each fetched one docs page and sent me a digest: plugins overview, plugin manifest reference, hooks reference, hooks guide, memory. Parts of the hooks reference and the end of the memory page came back as summaries, not the page's own text.
- I did not read the Proxify guide pages; they were not in the request.
- I wrote the list in the chat: for each of the six jobs, what the plugin has to do and which Claude Code features I would use, plus a few points that apply to all six.
- They asked me not to change any files. I changed none; this entry is the only new file.

**Files changed:** none

**Where it stands:** done. Waiting for them to say what comes next; nothing is built yet.
