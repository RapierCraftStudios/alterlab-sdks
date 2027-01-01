# browser-use-alterlab

A [browser-use](https://github.com/browser-use/browser-use) custom action that reads a URL directly and calls AlterLab only when the page is a challenge or block.

Keywords: browser-use, website-compatibility, challenge-resolution, ai-agents.

**[Get a free API key](https://alterlab.io/signup?utm_source=pypi&utm_medium=readme&utm_campaign=browser-use-alterlab)**: up to 5,000 free requests, no card required.

Need actions on websites too, such as signing in, filling forms or clicking through steps? [AlterLab Hands](https://www.npmjs.com/package/alterlab-hands) lets your AI tool do them in your own Chrome, with your approval: `npm i -g alterlab-hands` (free, early release).

## Install

```bash
pip install browser-use-alterlab
```

Not on PyPI yet? Install from source:

```bash
pip install "git+https://github.com/RapierCraftStudios/alterlab-sdks.git#subdirectory=browser-use-alterlab"
```

## Usage

```python
from browser_use import Controller
from alterlab_browser_use import register_alterlab_actions

controller = Controller()
register_alterlab_actions(controller)  # adds the fetch_blocked_page action
```

Set `ALTERLAB_API_KEY`, or a free trial key is requested. Detection is signal-based, with no domain lists.
