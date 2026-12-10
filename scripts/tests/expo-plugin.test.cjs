'use strict';
// The config plugin's edits, without Expo. Run: node --test scripts/tests/expo-plugin.test.cjs
const test = require('node:test');
const assert = require('node:assert/strict');
const e = require('../../plugin/edits');

const MAIN = `package com.example.app

import android.app.Application

class MainApplication : Application() {
  override fun onCreate() {
    super.onCreate()
    loadReactNative(this)
  }
}
`;
const GRADLE = 'apply plugin: "com.android.application"\nandroid {\n  namespace "com.example.app"\n}\n';
const opts = e.resolveOptions();
const count = (s, x) => s.split(x).length - 1;
const refuses = (fn, rx) => assert.throws(fn, (err) => {
  assert.ok(err instanceof e.TraceScoutPluginError, String(err));
  if (rx) assert.match(err.message, rx);
  return true;
});

test('every edit is a fixed point of itself', () => {
  const m = e.editMainApplication(MAIN, opts);
  assert.equal(e.editMainApplication(m, opts), m);
  const g = e.editAppBuildGradle(GRADLE);
  assert.equal(e.editAppBuildGradle(g), g);
  const p = e.editGradleProperties([]);
  assert.deepEqual(e.editGradleProperties(p), p);
  for (const s of [m, g]) {
    assert.equal(count(s, e.BEGIN), 1);
    assert.equal(count(s, e.END), 1);
  }
});

test('a changed option replaces the block instead of adding one', () => {
  const on = e.editMainApplication(MAIN, e.resolveOptions({ visualFrames: true, environment: 'staging' }));
  assert.match(on, /setFramesEnabled\(this, true\)/);
  const off = e.editMainApplication(on, opts);
  assert.equal(off, e.editMainApplication(MAIN, opts));
  assert.doesNotMatch(off, /staging/);
});

test('the application source outside the block is unchanged', () => {
  const m = e.editMainApplication(MAIN, opts).split('\n');
  const a = m.findIndex((l) => l.includes(e.BEGIN));
  const b = m.findIndex((l) => l.includes(e.END));
  assert.equal([...m.slice(0, a), ...m.slice(b + 1)].join('\n'), MAIN);
});

test('the SDK is configured before React Native loads, switches before the key', () => {
  const m = e.editMainApplication(MAIN, opts);
  const order = ['super.onCreate()', 'setFramesEnabled', 'RnSecureConfig.configure', 'RnTransport.start', 'loadReactNative(this)'];
  const at = order.map((x) => m.indexOf(x));
  assert.ok(at.every((x) => x > 0));
  assert.deepEqual([...at].sort((x, y) => x - y), at);
});

test('all optional capture is off, and off is written explicitly', () => {
  const m = e.editMainApplication(MAIN, opts);
  for (const s of ['setFramesEnabled', 'setNetworkCaptureEnabled', 'setInteractionCaptureEnabled']) {
    assert.match(m, new RegExp(`${s}\\(this, false\\)`));
  }
});

test('each switch moves only itself', () => {
  const map = { visualFrames: 'setFramesEnabled', networkCapture: 'setNetworkCaptureEnabled', interactionCapture: 'setInteractionCaptureEnabled' };
  for (const on of Object.keys(map)) {
    const m = e.editMainApplication(MAIN, e.resolveOptions({ [on]: true }));
    for (const [name, call] of Object.entries(map)) assert.ok(m.includes(`${call}(this, ${name === on})`), `${on}/${name}`);
  }
});

test('a capture switch accepts only a real boolean', () => {
  for (const v of ['false', 'true', 1, 0, null, {}]) refuses(() => e.resolveOptions({ networkCapture: v }), /true or false/);
});

test('a credential in the app config is refused without repeating it', () => {
  for (const name of ['ingestKey', 'apiKey', 'token', 'clientSecret', 'projectId']) {
    assert.throws(() => e.resolveOptions({ [name]: 'VALUE-THAT-MUST-NOT-LEAK' }), (err) => {
      assert.match(err.message, /TRACESCOUT_INGEST_KEY/);
      assert.doesNotMatch(err.message, /LEAK/);
      return true;
    });
  }
  refuses(() => e.resolveOptions({ framez: true }), /unknown option/);
  refuses(() => e.resolveOptions([]));
});

test('generated source names the build variables and no value', () => {
  process.env.TRACESCOUT_INGEST_KEY = 'SENTINEL-INGEST';
  process.env.TRACESCOUT_PROJECT_ID = 'SENTINEL-PROJECT';
  const out = e.editMainApplication(MAIN, e.resolveOptions()) + e.editAppBuildGradle(GRADLE);
  delete process.env.TRACESCOUT_INGEST_KEY;
  delete process.env.TRACESCOUT_PROJECT_ID;
  assert.doesNotMatch(out, /SENTINEL/);
  assert.match(out, /TRACESCOUT_INGEST_KEY/);
});

test('credentials come from the build environment only, never a Gradle property', () => {
  const g = e.editAppBuildGradle(GRADLE);
  assert.match(g, /providers\.environmentVariable\(name\)/);
  // A property in ~/.gradle for another app would be compiled in silently.
  assert.doesNotMatch(g, /gradleProperty|findProperty|project\.properties/);
});

test('text from the options cannot leave its string literal', () => {
  for (const v of ['a"b', 'a$b', 'a b', 'a\nb', '']) refuses(() => e.resolveOptions({ environment: v }), /environment/);
  for (const v of ['https://a.example/$x', 'https://a.example/"', 'https://u:p@a.example', 'https://a.example/?k=1',
    'http://a.example', 'http://10.0.2.2.evil.example', 'ftp://a.example', 'nope', 7]) {
    refuses(() => e.resolveOptions({ endpoint: v }), /endpoint/);
  }
  assert.equal(e.resolveOptions({ endpoint: 'https://a.example/' }).endpoint, 'https://a.example');
  assert.equal(e.resolveOptions({ endpoint: 'http://10.0.2.2:8080' }).endpoint, 'http://10.0.2.2:8080');
});

test('minSdk is raised to the floor and never lowered', () => {
  const p = (v) => ({ type: 'property', key: 'android.minSdkVersion', value: v });
  const other = { type: 'property', key: 'hermesEnabled', value: 'true' };
  assert.deepEqual(e.editGradleProperties([p('24'), other]), [other, p('26')]);
  assert.deepEqual(e.editGradleProperties([other]), [other, p('26')]);
  for (const v of ['26', '30']) assert.deepEqual(e.editGradleProperties([p(v), other]), [p(v), other]);
  assert.deepEqual(e.editGradleProperties([p('30'), p('24')]), [p('26')]);
});

test('an unrecognised project is refused instead of guessed at', () => {
  refuses(() => e.editMainApplication(MAIN.replace('super.onCreate()', 'init()'), opts), /found 0/);
  refuses(() => e.editMainApplication(MAIN + MAIN, opts), /found 2/);
  refuses(() => e.editMainApplication(MAIN.replace('loadReactNative', 'RnSecureConfig.configure(this)\n    loadReactNative'), opts), /by hand/);
  refuses(() => e.editAppBuildGradle('plugins {}'), /no android block/);
  const m = e.editMainApplication(MAIN, opts);
  refuses(() => e.editMainApplication(m.replace(e.END, ''), opts), /damaged/);
  refuses(() => e.editMainApplication(m + e.BEGIN, opts), /damaged/);
});
