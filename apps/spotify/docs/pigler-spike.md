# Spike: a "now playing" entry in the notification shade with Pigler (S8)

Status: **notes only, nothing built.** Not verified on N8.

## What Pigler is

[piglerorg/pigler](https://github.com/piglerorg/pigler) (GPL-3.0, so it may be
copied into Symspot with credit) is an indicator plugin for Symbian Belle,
written in Symbian C++. According to its README it offers indicator icons in the
notification shade, a tap handler that brings the app forward, and libraries for
Java and Qt. Its README is the only source for this note; its code was not built
or run here.

## What Symspot would get

- A shade entry "Song · Artist" while music plays, updated on track change, and
  a tap that opens Now Playing. That's the missing "Notification shade player"
  row of the quality plan.
- It would not add play/pause buttons in the shade: the indicator API shows a
  line of text and an icon, and a tap opens the app.

## Costs and risks

1. **Capabilities.** The plugin side runs inside the indicator server and needs
   `All -Tcb`. That means a hacked phone or a developer certificate. Symspot is
   self-signed today, so the plugin could only ship as a separate, optional SIS
   that the user installs knowingly.
2. **Stability.** A bug in a plugin loaded by a system server can freeze the
   phone (the plan says so). It needs testing on an N8 before any user sees it.
3. **Build.** A second C++ target (the plugin) plus the Qt client library in the
   shell. The Windows SIS workflow already builds C++; it would need a second
   package and signing step.
4. **Coupling.** The shell would call the Qt client on track change: the
   `QmlBridge` already sees every `/v1/state`, so the hook point exists.

## Recommendation (decision point for the owner)

Default: **leave it.** It's a separate optional SIS for users who already
run hacked phones, with a freeze risk that only N8 testing can rule out.
If the owner wants it: build the Pigler SIS as-is first, check on an N8 that an
icon appears and taps open Symspot, and only then wire the shell's track changes
to it.
