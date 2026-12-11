const { spawnSync } = require('node:child_process')

function commandFor(args, cliPath, windows) {
  if (args[0] === 'build' && !args.includes('--no-bundle')) {
    if (args.length !== 1) {
      throw new Error('Installer build options are not supported here; use the packaging build script.')
    }
    return [windows ? 'uv.exe' : 'uv', ['run', '--group', 'build', 'python', 'packaging/build_installer.py']]
  }
  return [process.execPath, [cliPath, ...args]]
}

if (require.main === module) {
  try {
    const [program, args] = commandFor(
      process.argv.slice(2),
      require.resolve('@tauri-apps/cli/tauri.js'),
      process.platform === 'win32',
    )
    const result = spawnSync(program, args, { stdio: 'inherit' })
    if (result.error) throw result.error
    process.exitCode = result.status ?? 1
  } catch (error) {
    console.error(error.message)
    process.exitCode = 1
  }
}

module.exports = { commandFor }
