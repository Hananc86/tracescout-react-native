'use strict';

/**
 * Expo config plugin. It does, during `expo prebuild`, the Android steps the
 * README otherwise asks for by hand: raise minSdk, read the project id and
 * ingest key when the app is built, and configure and start the SDK in
 * `MainApplication`.
 *
 * Android only. On iOS the pod still autolinks but nothing configures it, so
 * an iOS prebuild prints a warning rather than appearing to have worked.
 */

const {
  WarningAggregator,
  createRunOncePlugin,
  withAppBuildGradle,
  withGradleProperties,
  withInfoPlist,
  withMainApplication,
} = require('expo/config-plugins');

const edits = require('./edits');
const pkg = require('../package.json');

function withTraceScout(config, rawOptions) {
  const options = edits.resolveOptions(rawOptions);

  config = withGradleProperties(config, (mod) => {
    mod.modResults = edits.editGradleProperties(mod.modResults);
    return mod;
  });

  config = withAppBuildGradle(config, (mod) => {
    if (mod.modResults.language !== 'groovy') {
      throw new edits.TraceScoutPluginError('only a Groovy android/app/build.gradle is supported.');
    }
    mod.modResults.contents = edits.editAppBuildGradle(mod.modResults.contents);
    return mod;
  });

  config = withMainApplication(config, (mod) => {
    if (mod.modResults.language !== 'kt') {
      throw new edits.TraceScoutPluginError('only a Kotlin MainApplication is supported.');
    }
    mod.modResults.contents = edits.editMainApplication(mod.modResults.contents, options);
    return mod;
  });

  config = withInfoPlist(config, (mod) => {
    WarningAggregator.addWarningIOS(pkg.name,
      'the config plugin does not configure iOS yet. Follow the README, or nothing is captured.');
    return mod;
  });

  return config;
}

module.exports = createRunOncePlugin(withTraceScout, pkg.name, pkg.version);
