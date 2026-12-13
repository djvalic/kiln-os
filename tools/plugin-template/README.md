# __NAME__

A Kiln OS plugin. Say here what it does and how to use it.

```
ENABLE_PLUGIN NAME=__NAME__
__MACRO___HELLO NAME=you
```

Files:

- `plugin.json`: name, version, the plugin API it needs (`requires_os`),
  the printers it is made for (`devices`: `["*"]` when it works on any;
  `hardware` for what it needs, docs/plugin-api.md "Which printers")
- `plugin.cfg`: Klipper config, the `__MACRO___HELLO` macro
