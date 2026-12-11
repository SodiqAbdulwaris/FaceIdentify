const assert = require('node:assert/strict')
const { test } = require('node:test')
const { commandFor } = require('./tauri-wrapper.cjs')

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
