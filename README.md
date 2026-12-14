# @tracescout/react-native

Session replay and loss-accounted capture for React Native, for Android and iOS.

The SDK records what an application tells it: a route was entered, a navigation
happened, the app backgrounded, this route must never be recorded. Capture is
privacy-first by construction — text is masked before anything is rasterized,
and a screen the application declares off-limits is never traversed at all.

## Install

The package is published on the npm registry. `0.1.0-next.3` is the current
prerelease, under both the `next` and `latest` dist-tags:

```sh
npm install --save-exact @tracescout/react-native@0.1.0-next.3
cd ios && pod install
```

Pin the exact version while the package is a prerelease. The published tarball's
integrity is recorded in your lockfile; `npm ci` refuses a tarball that does not
match it.

To build the package from this repository instead (there is no lockfile here,
so use `npm install`):

```sh
npm install && npm run build && npm pack   # -> tracescout-react-native-<version>.tgz
```

and install that file in your application with
`npm install /path/to/tracescout-react-native-<version>.tgz`.

Autolinking registers the native module on both platforms: no `Podfile` edit
and no `MainApplication` package-list edit is needed. One **build-file** change
is required on Android, below.

### Required on Android: raise the app's `minSdkVersion` to 26

The SDK declares `minSdk 26` and the React Native template ships 24, so the
manifest merger stops the application's build until it raises its own floor:

```
> Task :app:processReleaseMainManifest FAILED
> Manifest merger failed : uses-sdk:minSdkVersion 24 cannot be smaller than
  version 26 declared in library [:tracescout_react-native] …
```

In the application's `android/build.gradle`, under `buildscript { ext { … } }`:

```diff
-        minSdkVersion = 24
+        minSdkVersion = 26
```

Raise it only as far as 26 — if your application already requires 27 or higher,
leave your own value alone. Do not suppress the merger with
`tools:overrideLibrary`: that declares support for API levels below the floor
the capture transport actually requires, and the requirement is real rather
than a warning to silence.

That one line is the whole native-build change. With it, a clean template
application compiles and links the module; see *Status* for exactly what was
measured, and *Supported versions* for what integrating costs.

### Expo (Android)

The package ships an Expo config plugin, so a project that uses `expo prebuild`
or EAS Build does not edit native files. Add it to the app config:

```json
{
  "expo": {
    "plugins": [["@tracescout/react-native", { "environment": "production" }]]
  }
}
```

Set the project id and ingest key in the environment of the **native build**:

```sh
export TRACESCOUT_PROJECT_ID=...  TRACESCOUT_INGEST_KEY=...
npx expo run:android
```

On EAS Build, create both as EAS environment variables. Do not use an
`EXPO_PUBLIC_` name: those are inlined into the JavaScript bundle. They are not
plugin options either, and the plugin refuses them there. Nothing `expo prebuild`
writes contains the values; the key is compiled into the app, as it is in any
client, so use an ingest key and never a secret one. A build without both
prints a warning and reports nothing. Only the environment is read: a Gradle
property with the same name is ignored.

| option | default | |
|---|---|---|
| `environment` | `production` | |
| `endpoint` | `https://api.tracescout.com` | must be https, except for a server on your own machine |
| `visualFrames` | `false` | see *Privacy settings* |
| `networkCapture` | `false` | see *Privacy settings* |
| `interactionCapture` | `false` | see *Privacy settings* |

The plugin writes all three capture switches at every launch, including when
they are off. Change them through the plugin: a value set elsewhere lasts only
until the next launch.

The switches are written into the native project when `expo prebuild` runs. If
you commit the generated `android/` directory, EAS Build does not run prebuild,
so after changing any plugin option run `npx expo prebuild --platform android
--clean` and commit the result; otherwise the build keeps the previous values,
including a capture switch you turned off.

The plugin raises `minSdkVersion` to 26. If you also use `expo-build-properties`
with a lower `minSdkVersion`, list this plugin **before** it, or set 26 there:
the plugin listed first has the last word.

What it does not cover:

- **Expo Go** cannot load native modules that it does not contain. Use a
  development build.
- **Screen layout** is recorded only for routes whose root view your app names
  with `hostAttached`, as the example does. Nothing about this is specific to
  Expo.
- **iOS** is not configured by the plugin. The pod autolinks and stays inactive.
- **Over-the-air updates.** An update replaces JavaScript only. A change to the
  plugin options, the project id or the key needs a new native build. Sessions
  carry the version and build number of the **installed native app**, so
  sessions from an updated bundle are not distinguishable from those of the
  bundle embedded in the same build, and no update id is recorded. The bundle
  that ran cannot be identified from the session.

There is a working app in [examples/expo](https://github.com/Hananc86/tracescout-react-native/tree/main/examples/expo).

### Supported versions

The declared range is what the package allows. The "measured" column names the
single toolchain a claim was actually exercised against **and the version of
this package it was exercised with** — the two are not always the same version,
and a measurement is never carried forward to a later one. Every other
combination in the declared range is expected to work and has not been built
here. Nothing in this table is a tested matrix.

| | declared | measured |
|---|---|---|
| React Native | `>= 0.73` | **0.88.1** — run at next.1, built at next.3 (Android and iOS) |
| Android | minSdk **26** | at next.3: compileSdk 37, buildTools 37.0.0, targetSdk 36, Gradle 9.4.1, Kotlin 2.2.0, JDK 21 — bare React Native: **release build only, not run**; Expo: see its row |
| iOS | 13.4 or later, Swift 5.9 | next.3 from the registry: CocoaPods 1.15.2, Xcode 26.3, iOS Simulator SDK 26.2 — unsigned release build for the simulator, **not run**; run at next.1 on an iOS 18.5 simulator |
| New Architecture | works | the module is a classic bridge module, which the New Architecture supports through interop |
| Expo | Android, SDK 58 development builds, through the config plugin below. Not Expo Go, not iOS | Expo 58.1.2, React Native 0.88.2 (next.3): development build and minified release build run on an Android API-35 emulator, uploading to a test instance of the TraceScout API |

Installing this SDK raises an Android application's `minSdk` to 26, because the
capture transport's floor is 26 and that propagates through the manifest
merger. That is a support-matrix decision, not a build warning to suppress —
it is the required build-file change described under *Install*.

### Permissions it adds

The SDK's own manifest declares two permissions, and its WorkManager dependency
contributes three more through the manifest merger. Measured on a merged
release manifest, not estimated:

| permission | contributed by |
|---|---|
| `INTERNET`, `ACCESS_NETWORK_STATE` | this SDK, to upload captured records |
| `FOREGROUND_SERVICE`, `RECEIVE_BOOT_COMPLETED`, `WAKE_LOCK` | `androidx.work`, which the SDK uses to defer a drain when there is no usable network |

It declares no location, storage, camera, contacts or advertising-identifier
permission, and reads no hardware or advertising identifier.

## Configure

The ingest credential is installed in **native** code, by your application.
There is no JavaScript method that accepts a key: handing a plaintext
credential to the JavaScript runtime would defeat the platform keystore that
protects it. You supply your own project id and ingest key; this package
contains no credential of any kind.

**Android** — `MainApplication.onCreate`:

```kotlin
import com.tracescout.mobile.rn.RnSecureConfig

override fun onCreate() {
  super.onCreate()
  RnSecureConfig.configure(
    this,
    projectId   = BuildConfig.TRACESCOUT_PROJECT_ID,
    ingestKey   = BuildConfig.TRACESCOUT_INGEST_KEY,
    environment = "production",
    baseUrl     = "https://api.tracescout.com",
  )
}
```

On Android the key is encrypted with an AES-256/GCM key held in the Android
Keystore and never extractable from it. The plaintext key is never written to
AsyncStorage, SharedPreferences, the JavaScript bundle, a log, a bridge
response or crash metadata.

**iOS** — `application(_:didFinishLaunchingWithOptions:)`:

```swift
import TraceScoutRN

SecureConfig.configure(
  projectId: "YOUR_PROJECT_ID",
  ingestKey: yourIngestKey,
  environment: "production",
  endpoint: "https://api.tracescout.com"
)
```

On iOS the credential is held in the keychain. Note the argument is
`endpoint:`, where Android's is `baseUrl`.

### Start the uploader

Configuring stores the credential; it does not start the upload transport.
Start it once, in the same native place, immediately after configuring:

```kotlin
RnTransport.start(this)              // Android, import com.tracescout.mobile.rn.RnTransport
```

```swift
RnTransport.shared.start()           // iOS
```

Both are idempotent, so a second call cannot start a second uploader.

Until this runs, `state()` reports `NOT_CONFIGURED` and nothing is ever
uploaded. What else happens differs by platform, and both were measured in a
clean application at **0.1.0-next.1**: on **Android** the SDK still accepts each call and reports
`RECORDED`, so semantics are captured and never sent; on **iOS** the transport
owns session identity, so calls report `NOT_CONFIGURED` or `NO_SESSION` and
nothing is captured at all. After it runs, `state()` reports `READY` on both.

That one call is the difference between an SDK that is installed and an SDK
that is reporting, so check `state()` once during integration.

## Use

```ts
import TraceScout from '@tracescout/react-native';

await TraceScout.startSession('home');

// On navigation.
await TraceScout.navigate('home', 'checkout', 'Checkout', 'push');

// A screen that must never be recorded. Declared before it renders, so its
// content never enters the capture path.
await TraceScout.declareNeverRecord('payment_details');

// From an AppState listener.
await TraceScout.lifecycle('background');
```

Every call resolves to a short outcome string and never rejects. An
observability SDK that throws into its host has done more damage than the
problem it was installed to find. If the native module is not linked, calls
resolve to `unavailable:native_module_not_linked` and `isAvailable()` is
`false`.

### Privacy settings

Privacy is native and is not settable from JavaScript, so a JavaScript bug
cannot widen what is captured.

| setting | default | where |
|---|---|---|
| text, inputs, labels and images | protected | always; masking happens before rasterization |
| visual frames | **off** | `RnSecureConfig.setFramesEnabled(context, true)` |
| network capture | **off** | `RnSecureConfig.setNetworkCaptureEnabled(context, true)` |
| interaction capture | **off** | `RnSecureConfig.setInteractionCaptureEnabled(context, true)` |
| never-record screens | none | `declareNeverRecord(routeId)` from JavaScript |

`declareNeverRecord` is the one privacy control exposed to JavaScript, because
it can only ever *reduce* what is captured.

## API

| | |
|---|---|
| `isAvailable()` | whether the native module is linked and callable now |
| `startSession(initialRouteId?)` | begin a session |
| `navigate(from, to, toName?, transition?)` | record a navigation |
| `screenSnapshot(routeId)` | snapshot the named route as it is now |
| `lifecycle(transition)` | record a lifecycle transition |
| `declareNeverRecord(routeId, never?)` | never record this route |
| `hostAttached(routeId, hostId, rootHandle?)` | declare a capture-root owner |
| `hostReadinessPending` / `hostReady` / `hostFailed` / `hostDetached` | host readiness |
| `identify(userId)` | name the end user this session belongs to |
| `state()` | transport state; status only, never records or credentials |

Session identity, project, environment, protocol version, sequence numbers,
both clocks and the privacy posture are native and have no parameter to set.

## Status

A prerelease, published on the npm registry as `0.1.0-next.3` (dist-tags `next`
and `latest`). It is the package built from this repository's `main`.

What has been measured, stated per version — a proof belongs to the version it
was run against and is not inherited by a later one:

- **0.1.0-next.3 (this version) — Android.** An application
  generated from the official React Native template (0.88.1) installed this
  version from the npm registry, autolinked it, type-checked the public entry
  point against the shipped types, and built both the autolinked module and the
  whole application to a release APK, after the one required `minSdkVersion`
  change above. The installed copy under `node_modules` was byte-identical to
  all 253 files in the published tarball, so nothing was being read from a
  source tree. That bare React Native application was not run.
  An **Expo 58** application using the config plugin was built and **run** on
  an Android API-35 emulator, as a development build and as a minified release
  build. In both, routes, lifecycle and the layout of two screens were recorded,
  uploaded to a test instance of the TraceScout API and read back from its
  storage. The screen declared never-recorded was stored as shown, with no
  layout.
- **0.1.0-next.3 (this version) — iOS.** The same template application
  installed this version from the npm registry, `pod install` resolved the
  `TraceScoutRN` pod from `node_modules`, and an unsigned release build for the
  iOS simulator compiled the pod and linked its native module into the app.
  With the package's podspec removed from that installed copy, the pod and the
  native module were absent from the build, so the check detects a missing
  native integration. The application was not run.
- **0.1.0-next.1 — an integration run on both platforms.** A clean React
  Native 0.88.1 host application was built and launched against the next.1
  artifact, and 15/15 JavaScript bridge calls were exercised on an Android
  API-35 emulator and an iOS 18.5 simulator. That is next.1's evidence and is
  not re-claimed for next.3. It was an integration proof only: it ran against
  a synthetic ingest key and an unroutable endpoint, so nothing was uploaded
  and no server received a chunk.

So the strongest current claim for **this** version is that it installs from
the registry, autolinks, type-checks and builds on Android and iOS, and that an
Expo application runs it on an Android emulator and uploads to a test instance
of the TraceScout API. The iOS runtime evidence is next.1's, and no version here
has been shown to upload to the production service.

`identify` is new in this prerelease. It is declared by all four native and
JavaScript surfaces, the Android library compiles with it exposed to the React
bridge, and the native implementation it forwards to carries its own tests in
the upstream SDK — but it has **not** yet been exercised from JavaScript on a
device, so it is listed here as unvalidated rather than as tested. See the
repository for what each release was tested against.

## License

MIT. See [LICENSE](./LICENSE) and [NOTICE](./NOTICE).
