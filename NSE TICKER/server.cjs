const http=require('http')
const fs=require('fs')
http.createServer((req,res)=>{
 res.setHeader('Content-Type','text/html; charset=utf-8')
 res.setHeader('Cache-Control','no-store')
 res.end(fs.readFileSync(req.url==='/display.html'?'display.html':'index.html'))
}).listen(8765,'127.0.0.1')