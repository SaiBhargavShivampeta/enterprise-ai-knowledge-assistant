import {chromium} from 'playwright-core'
import fs from 'node:fs'
import assert from 'node:assert/strict'
const [port,fixture]=process.argv.slice(2)
const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'msedge',headless:true})
try{
 const p=await browser.newPage({viewport:{width:1280,height:820}})
 p.setDefaultTimeout(45000)
 await p.goto('http://127.0.0.1:'+port)
 await p.locator('[name=login]').fill('Avery')
 await p.locator('[name=password]').fill(fs.readFileSync(0,'utf8'))
 await p.getByText('Sign in',{exact:true}).click()
 await p.locator('[type=file]').setInputFiles(fixture)
 await p.getByText('1 ready').waitFor({state:'attached'})
 let release
 const gate=new Promise(resolve=>release=resolve)
 let started
 const seen=new Promise(resolve=>started=resolve)
 await p.route('**/api/chat/stream',async route=>{started();await gate;await route.continue()})
 await p.locator('[name=q]').fill('What is the Helios retention period?')
 await p.getByTitle('Send').click()
 await Promise.race([seen,p.waitForTimeout(3000)])
 await p.locator('[type=file]').setInputFiles({name:'Apollo.pdf',mimeType:'application/pdf',buffer:fs.readFileSync(fixture)})
 await p.getByText(/Queued Apollo/).waitFor()
 release()
 await p.locator('article p').getByText(/47 days/).first().waitFor({timeout:5000}).catch(async()=>{await p.getByText(/47 days/).first().waitFor()})
 assert.equal(await p.locator('article').count(),1)
 await p.getByText(/Queued Apollo/).waitFor()
 await p.locator('.chip').first().click()
 await p.locator('dialog mark').waitFor()
 await p.screenshot({path:'../docs/evidence.png'})
 await p.getByTitle('Close').click()
 await p.screenshot({path:'../docs/workspace.png'})
 for(const width of [375,320]){
   await p.setViewportSize({width,height:750})
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&document.querySelector('.composer button').getBoundingClientRect().right<=innerWidth))
 }
 await p.screenshot({path:'../docs/mobile.png',fullPage:true})
 await p.getByText('Library',{exact:true}).click()
 await p.locator('article small').filter({hasText:'ready'}).nth(1).waitFor()
 p.on('dialog',d=>d.accept())
 await p.getByTitle('Delete').first().click()
 await p.getByText('1 ready').waitFor({state:'attached'})
 await p.getByText('Activity',{exact:true}).click()
 await p.getByText(/Avery · delete/).waitFor()
 await p.getByTitle('Sign out').click()
 await p.locator('[name=login]').waitFor()
 console.log('Browser workflow passed')
}finally{await browser.close()}
