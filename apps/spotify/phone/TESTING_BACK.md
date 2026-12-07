<!-- coderabbit-ai-generated:v1 -->

# Root Back and Exit: Belle acceptance tests

Use a Belle phone with a shell built from the revision under test. Pair with the relay, enable song popups, and add the Symspot home screen widget. These checks exercise the real task switch, which the host tests can't observe.

| Setup and action | Expected result |
| --- | --- |
| Play Spotify on the phone. From each of Home, Search, and Library, tap the toolbar Back button. After each tap, reopen Symspot from the task switcher. | The foreground changes without an exit prompt. Audio continues, and the existing Symspot task returns to the same tab. |
| Play a local file on the phone, return to the root page, and tap Back. Then tap the widget. | Audio continues in the background, and tapping the widget restores the running app. |
| Play Spotify on another device and tap Back from Symspot's root page. Skip a track on that device while Symspot is hidden, then tap the song popup. | The other device keeps playing. The widget updates to the new track, and tapping the popup restores Symspot. |
| Pause playback on the phone, then tap Back from the root page. | Symspot closes without a prompt and is no longer listed in the task switcher. |
| Start playback on the phone and choose Options → Exit. Cancel once, then choose Exit again and confirm. | Cancel keeps Symspot visible and playing. Confirm closes the app and stops phone playback. |
