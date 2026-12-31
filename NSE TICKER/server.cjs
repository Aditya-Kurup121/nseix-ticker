const { spawn } = require('node:child_process')
const path = require('node:path')

const app = spawn('python', ['main.py', 'start', '--no-open'], {
  cwd: path.resolve(__dirname, '..'),
  stdio: 'inherit'
})
app.on('error', error => { console.error(error); process.exitCode = 1 })
app.on('exit', code => { process.exitCode = code ?? 1 })
