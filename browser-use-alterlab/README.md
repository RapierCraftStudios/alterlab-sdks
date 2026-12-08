# browser-use-alterlab

A [browser-use](https://github.com/browser-use/browser-use) custom action that reads a URL directly and calls [AlterLab](https://alterlab.io) only when the page is a challenge or block.

Keywords: browser-use, website-compatibility, challenge-resolution, ai-agents.

## Install

```bash
pip install browser-use-alterlab
```

## Usage

```python
from browser_use import Controller
from alterlab_browser_use import register_alterlab_actions

controller = Controller()
register_alterlab_actions(controller)  # adds the fetch_blocked_page action
```

Set `ALTERLAB_API_KEY`, or a free trial key is requested. Detection is signal-based, with no domain lists.
