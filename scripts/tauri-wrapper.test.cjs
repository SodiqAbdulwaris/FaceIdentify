const assert = require('node:assert/strict')
const { test } = require('node:test')
const { commandFor } = require('./tauri-wrapper.cjs')
const baseConfig = require('../desktop/src-tauri/tauri.conf.json')
const installerConfig = require('../desktop/src-tauri/tauri.installer.conf.json')

test('plain build invokes the complete installer build', () => {
  const [program, args] = commandFor(['build'], 'cli.js', true)
  assert.equal(program, 'uv.exe')
  assert.deepEqual(args, ['run', '--group', 'build', 'python', 'packaging/build_installer.py'])
})

test('development and non-bundled builds go to Tauri', () => {
  assert.deepEqual(commandFor(['dev'], 'cli.js', false)[1], ['cli.js', 'dev'])
  assert.deepEqual(commandFor(['build', '--debug', '--no-bundle'], 'cli.js', false)[1], [
    'cli.js', 'build', '--debug', '--no-bundle',
  ])
})

test('unsupported bundled options fail instead of creating an incomplete installer', () => {
  assert.throws(() => commandFor(['build', '--debug'], 'cli.js', true), /not supported/)
})

test('direct Tauri builds cannot create a bundle without the packaged resources', () => {
  assert.equal(baseConfig.bundle.active, false)
  assert.equal(installerConfig.bundle.active, true)
  assert.ok(installerConfig.bundle.resources['../../build/dist/faceidentify-backend'])
  assert.ok(installerConfig.bundle.resources['../../build/ffmpeg-state/runtime/ffmpeg'])
})
