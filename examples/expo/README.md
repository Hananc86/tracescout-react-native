# Expo example (Android development build)

A minimal Expo app that uses `@tracescout/react-native` through its config
plugin. It needs a native build: Expo Go cannot load the SDK. The native
`android` directory is generated and not committed.

From the repository root, pack the SDK and make a working copy:

```sh
scripts/expo-consumer.sh /tmp/tracescout-expo
```

That also runs the prebuild twice and checks the result. Then build it with
your own project id and ingest key in the environment, never in `app.json`:

```sh
cd /tmp/tracescout-expo
export TRACESCOUT_PROJECT_ID=... TRACESCOUT_INGEST_KEY=...
npx expo run:android
```

`app.json` sends to `http://10.0.2.2:18080`, a server on the machine running
the emulator. Remove `endpoint` to send to TraceScout.
