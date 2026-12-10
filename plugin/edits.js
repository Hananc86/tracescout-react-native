'use strict';

/**
 * The edits the Expo config plugin makes, as pure text and data functions.
 * They depend on nothing, so they can be tested without Expo installed.
 *
 * Every edit is idempotent: applying one to its own output changes nothing,
 * so running `expo prebuild` again over an existing native project does not
 * accumulate a second copy.
 */

const PACKAGE = '@tracescout/react-native';
const MIN_SDK = 26;
const BEGIN = `// @generated begin ${PACKAGE} - edited by its Expo config plugin, do not change by hand`;
const END = `// @generated end ${PACKAGE}`;

class TraceScoutPluginError extends Error {
  constructor(message) {
    super(`[${PACKAGE}] ${message}`);
    this.name = 'TraceScoutPluginError';
  }
}

const DEFAULTS = Object.freeze({
  environment: 'production',
  endpoint: 'https://api.tracescout.com',
  visualFrames: false,
  networkCapture: false,
  interactionCapture: false,
});

const SWITCHES = ['visualFrames', 'networkCapture', 'interactionCapture'];

// Names a developer might reasonably try. Each gets an answer that says where
// the value goes instead. No message ever repeats the value itself.
const BUILD_VALUES = /key|token|secret|credential|password|project/i;

// Hosts a development build may reach without TLS: this machine, the Android
// emulator's alias for it, and nothing else.
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '10.0.2.2']);

function resolveOptions(options) {
  if (options === undefined || options === null) return { ...DEFAULTS };
  if (typeof options !== 'object' || Array.isArray(options)) {
    throw new TraceScoutPluginError('the plugin options must be an object.');
  }
  for (const name of Object.keys(options)) {
    if (Object.prototype.hasOwnProperty.call(DEFAULTS, name)) continue;
    if (BUILD_VALUES.test(name)) {
      throw new TraceScoutPluginError(
        `"${name}" is not a plugin option. The app config is committed and is embedded in the ` +
        'JavaScript manifest, so the project id and ingest key are read only at native build ' +
        'time, from TRACESCOUT_PROJECT_ID and TRACESCOUT_INGEST_KEY.');
    }
    throw new TraceScoutPluginError(
      `unknown option "${name}". Options: ${Object.keys(DEFAULTS).join(', ')}.`);
  }
  const out = { ...DEFAULTS };
  for (const [name, value] of Object.entries(options)) {
    if (value !== undefined) out[name] = value;
  }
  // Strictly boolean: the string "false" is truthy, and a capture switch must
  // not be turned on by a quoted word.
  for (const name of SWITCHES) {
    if (typeof out[name] !== 'boolean') {
      throw new TraceScoutPluginError(`"${name}" must be true or false.`);
    }
  }
  if (typeof out.environment !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(out.environment)) {
    throw new TraceScoutPluginError(
      '"environment" must be 1 to 64 letters, digits, dots, dashes or underscores.');
  }
  out.endpoint = resolveEndpoint(out.endpoint);
  return out;
}

function resolveEndpoint(value) {
  const refuse = (why) => new TraceScoutPluginError(`"endpoint" ${why}`);
  let url;
  try {
    url = new URL(value);
  } catch {
    throw refuse('must be an absolute URL.');
  }
  if (url.username || url.password || url.search || url.hash) {
    throw refuse('must not carry credentials, a query string or a fragment.');
  }
  const local = url.protocol === 'http:' && LOCAL_HOSTS.has(url.hostname);
  if (url.protocol !== 'https:' && !local) {
    throw refuse(`must be https (http is accepted only for ${[...LOCAL_HOSTS].join(', ')}).`);
  }
  const normal = `${url.protocol}//${url.host}${url.pathname.replace(/\/+$/, '')}`;
  // The value is written into Kotlin source, so only characters that cannot
  // end or interpolate a string literal are accepted.
  if (!/^[A-Za-z0-9:/._-]+$/.test(normal)) throw refuse('contains an unsupported character.');
  return normal;
}

/** Remove a block this plugin wrote earlier, leaving the rest untouched. */
function stripBlock(contents, what) {
  const begins = contents.split(BEGIN).length - 1;
  const ends = contents.split(END).length - 1;
  if (begins === 0 && ends === 0) return contents;
  const from = contents.indexOf(BEGIN);
  const to = contents.indexOf(END);
  if (begins !== 1 || ends !== 1 || to < from) {
    throw new TraceScoutPluginError(
      `the generated block in ${what} is damaged. Run "expo prebuild --clean" to regenerate it.`);
  }
  const start = contents.lastIndexOf('\n', from) + 1;
  const newline = contents.indexOf('\n', to);
  return contents.slice(0, start) + (newline < 0 ? '' : contents.slice(newline + 1));
}

const GRADLE_BLOCK = `${BEGIN}
// The values are read here, when the native app is built, from the environment
// of that build only. They are never written into this file, and a Gradle
// property is not consulted: one kept in ~/.gradle for another app would be
// compiled into this one without a warning.
android {
    defaultConfig {
        ['TRACESCOUT_PROJECT_ID', 'TRACESCOUT_INGEST_KEY'].each { name ->
            def value = (providers.environmentVariable(name).getOrNull() ?: '').trim()
            if (!(value ==~ /[A-Za-z0-9._-]*/)) {
                throw new GradleException(name + ' contains an unsupported character.')
            }
            if (value.isEmpty()) {
                logger.warn('[${PACKAGE}] ' + name + ' is not set: this build will not report to TraceScout.')
            }
            buildConfigField 'String', name, '"' + value + '"'
        }
    }
}
${END}
`;

/** Add the native build values to `android/app/build.gradle`. */
function editAppBuildGradle(contents) {
  const base = stripBlock(contents, 'android/app/build.gradle');
  if (!/^\s*android\s*\{/m.test(base)) {
    throw new TraceScoutPluginError('android/app/build.gradle has no android block.');
  }
  return `${base.replace(/\s*$/, '')}\n\n${GRADLE_BLOCK}`;
}

function kotlinBlock(options, indent) {
  const pkg = 'com.tracescout.mobile.rn';
  const lines = [
    BEGIN,
    'runCatching {',
    // Always written, not only when on. The switches persist on the device, so
    // a build that stopped asking for one would otherwise keep an older
    // build's answer.
    `  ${pkg}.RnSecureConfig.setFramesEnabled(this, ${options.visualFrames})`,
    `  ${pkg}.RnSecureConfig.setNetworkCaptureEnabled(this, ${options.networkCapture})`,
    `  ${pkg}.RnSecureConfig.setInteractionCaptureEnabled(this, ${options.interactionCapture})`,
    '  if (BuildConfig.TRACESCOUT_PROJECT_ID.isNotEmpty() && BuildConfig.TRACESCOUT_INGEST_KEY.isNotEmpty()) {',
    `    ${pkg}.RnSecureConfig.configure(`,
    '      this,',
    '      projectId = BuildConfig.TRACESCOUT_PROJECT_ID,',
    '      ingestKey = BuildConfig.TRACESCOUT_INGEST_KEY,',
    `      environment = "${options.environment}",`,
    `      baseUrl = "${options.endpoint}",`,
    '    )',
    `    ${pkg}.RnTransport.start(this)`,
    '  }',
    '}.onFailure { android.util.Log.w("TraceScout", "not started: " + it.javaClass.simpleName) }',
    END,
  ];
  return lines.map((line) => (line ? indent + line : line)).join('\n') + '\n';
}

/** Configure and start the SDK in `MainApplication.kt`, inside `onCreate`. */
function editMainApplication(contents, options) {
  const base = stripBlock(contents, 'MainApplication.kt');
  if (/\bRnSecureConfig\s*\.\s*configure\s*\(/.test(base)) {
    throw new TraceScoutPluginError(
      'MainApplication already configures the SDK by hand. Remove that code or remove this plugin.');
  }
  const anchor = /^([ \t]*)super\.onCreate\(\)[ \t]*\r?\n/gm;
  const found = [...base.matchAll(anchor)];
  if (found.length !== 1) {
    throw new TraceScoutPluginError(
      `expected one super.onCreate() line in MainApplication.kt and found ${found.length}. ` +
      'Configure the SDK by hand, as the README describes.');
  }
  const at = found[0].index + found[0][0].length;
  return base.slice(0, at) + kotlinBlock(options, found[0][1]) + base.slice(at);
}

/** Raise the app's minSdk to the SDK's floor; a higher one is left alone. */
function editGradleProperties(properties) {
  const key = 'android.minSdkVersion';
  const current = properties.filter((p) => p.type === 'property' && p.key === key);
  // The last entry is the one Gradle uses.
  const value = current.length ? Number(current[current.length - 1].value) : NaN;
  if (value >= MIN_SDK) return properties;
  return [
    ...properties.filter((p) => !(p.type === 'property' && p.key === key)),
    { type: 'property', key, value: String(MIN_SDK) },
  ];
}

module.exports = {
  BEGIN,
  END,
  DEFAULTS,
  MIN_SDK,
  TraceScoutPluginError,
  editAppBuildGradle,
  editGradleProperties,
  editMainApplication,
  resolveOptions,
};
