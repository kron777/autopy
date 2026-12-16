"""AutoPy Hub local-first workspace style. All resources ship in the app."""
STYLE = """
@font-face{font-family:Hub;src:url('./regular.woff') format('woff');font-weight:400;font-display:swap}
@font-face{font-family:Hub;src:url('./bold.woff') format('woff');font-weight:650 900;font-display:swap}
:root{color-scheme:dark;--bg:#090f17;--panel:#101a26;--rule:#263343;--muted:#a1b2c7;--fg:#eef4fb;--accent:#65e9cf;--warn:#ffbf7f;--pad:clamp(20px,1.75vw,30px);--gap:22px}
*{box-sizing:border-box}
[hidden],.cloud[hidden]{display:none!important}
body{margin:0;color:var(--fg);font:15px/1.55 Hub,'DejaVu Sans',sans-serif;min-height:100vh;
 background:radial-gradient(ellipse at 8% 0,#15304655,transparent 64%),var(--bg);-webkit-font-smoothing:antialiased}
main,.bar{width:92%;max-width:1504px;margin:auto}
header{background:#0c151ff5;border-bottom:1px solid var(--rule)}
.bar,.logo,.toptools,.line,.tools,.device,.provider,h2,.submit small,#guide summary,.test,button.quiet,.go{display:flex;align-items:center}
.bar{height:82px}.logo{font-size:23px;font-weight:700;letter-spacing:-.9px;color:var(--fg)}
.logo img{display:block;object-fit:contain}
.logo img{margin-right:12px}.logo span{color:#c5d1e3;font-weight:400;margin-left:6px}
.logo:hover{text-decoration:none}.toptools{margin-left:auto}.toptools>*+*{margin-left:24px}
.version{font-size:12px;color:var(--muted);margin-left:14px;border:1px solid #2e3b49;border-radius:6px;padding:2px 7px}
.device,#guide summary{font-size:14px;color:#becbdd}
.device{border-right:1px solid var(--rule);padding-right:24px}
#guide{position:relative;z-index:3}
#guide>div{position:absolute;right:-36px;top:calc(100% + 14px);width:min(370px,92vw);border:1px solid #3e5163;padding:22px;background:var(--panel);border-radius:13px;box-shadow:0 18px 60px #0009}
#guide summary{list-style:none;margin:0;font-weight:400}
#guide summary:hover{color:var(--accent)}#guide p{font-size:14px;margin:12px 0 0}
main{padding-top:clamp(20px,3.4vh,38px);padding-bottom:16px}
.line{justify-content:space-between;flex-wrap:wrap;gap:8px}.tools{flex-wrap:wrap;margin:-4px}
.tools>*{margin:4px}.tools>small{margin-right:12px}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(364px,31%);gap:var(--gap);align-items:start}
.stack,aside{display:grid;align-content:start;gap:var(--gap);min-width:0}
section{border-radius:15px;background:var(--panel);box-shadow:0 6px 20px #020a101f,inset 0 1px #ffffff03;border:1px solid var(--rule);min-width:0;padding:var(--pad)}
h1,h2,h3,p{margin:0 0 12px}h1{font-size:29px;line-height:1.25;letter-spacing:-.92px;font-weight:700}
h2{font-size:18px;line-height:1.35;letter-spacing:-.43px}h3{font-size:15px}
small{font-size:13px}p,small,.muted{color:var(--muted)}
a,.link{color:var(--accent);text-decoration:none}a:hover,.link:hover{text-decoration:underline}
.eyebrow,.mono{font:600 11.5px/1.5 Hub,sans-serif;letter-spacing:1.65px;color:#a1b5ce;text-transform:uppercase}
.amber{color:var(--warn)}.gap{margin:14px 0}.block{display:block;margin:8px 0}
.ico{display:inline-block;flex:none;background:url(./tools.png) no-repeat;background-size:2400% 100%;width:1em;height:1em;font-size:18px;margin-right:8px;vertical-align:middle}
h2 .ico{font-size:22px;margin-right:10px}
form{margin:0;min-width:0}
label{display:block;font-size:14px;margin:8px 0;font-weight:700}
textarea,select,input,button,.btn{font:inherit;color:inherit;border-radius:8px;padding:10px 14px;border:1px solid #36485d}
select,textarea,input{background:#0b131e}select{max-width:100%;min-width:0;cursor:pointer;font-size:14px;min-height:44px}
input{accent-color:var(--accent)}
textarea{width:100%;display:block;resize:vertical;min-height:105px;line-height:1.7;margin:0 0 16px;caret-color:var(--accent);padding:16px}
::placeholder{color:#8597ad;opacity:1}
textarea:focus,select:focus,input:focus,:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
[readonly]{color:#bbd4de}
button,.btn{cursor:pointer;background:#1c2d3c;font-weight:700;font-size:14px;transition:background .16s,border-color .16s}
button:hover,.btn:hover{border-color:#70a6b9;text-decoration:none}
button.go{background:var(--accent);border-color:var(--accent);color:#052f2b;min-height:44px;justify-content:center;padding:10px 22px;letter-spacing:-.2px}
button.go:hover{background:#9affea}button:disabled{cursor:wait;opacity:.6}
button.link{background:none;border:0;padding:3px 0;font-size:14px;font-weight:400}
button.quiet{font:400 13px Hub,sans-serif;min-height:33px;padding:7px 11px;background:#182536;border-color:#314154;color:#d3dfed}
button.quiet:hover{background:#203347;border-color:#526477}button.quiet i{font-size:16px}
hr{border:0;border-top:1px solid var(--rule);margin:20px 0}
.notice,.result{border:1px solid #2d6059;background:#102e2f;color:#b2fbeb;padding:12px 16px;margin-bottom:18px;border-radius:8px;overflow-wrap:anywhere}
.result{font-size:13px;margin:10px 0 0}
.warning,.result[data-status=error]{background:#34291e;border-color:#a86e38;color:#ffdbb7}
.result[data-status=pending]{color:#cce5ff;border-color:#385570;background:#152b40}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;line-height:1.65;max-height:440px;overflow:auto;background:#0c1520;padding:16px;border-radius:8px;margin:10px 0}
summary{cursor:pointer;font-weight:700}details[open] summary{margin-bottom:13px}
.label,.wrap,aside small,.signal small{overflow-wrap:anywhere}.signal small,.label{display:block;font-size:13px;color:var(--muted)}
.signal{padding:11px 0;border-top:1px solid var(--rule);font-size:14px}
#slow{display:none}
.steps{display:grid;grid-template-columns:repeat(4,1fr);gap:9px;margin:20px 0 4px}
.steps span{font-size:13px;border-top:3px solid #314557;padding-top:7px;color:var(--muted)}.steps .lit{border-color:var(--accent);color:var(--accent)}
.editor{padding:0;overflow:hidden}
.hero{background:linear-gradient(105deg,#142535 5%,#102534 55%,#172039);position:relative;isolation:isolate;padding:var(--pad);border-bottom:1px solid #304256}
/* Keep the crossover visible as the header clips the enlarged strands. */
.hero::before{content:'';position:absolute;top:0;right:0;width:53%;height:100%;background:url(./wave.png) 64% 56%/300% 300% no-repeat;z-index:-1;pointer-events:none;
 --fade-start:clamp(0px,455px - 88.68%,26%);
 --fade:linear-gradient(to right,transparent var(--fade-start),#000 calc(var(--fade-start) + 30%));
 -webkit-mask-image:var(--fade);mask-image:var(--fade)}
.hero h1{color:var(--accent);font-size:clamp(26px,1.7vw,31px);margin-bottom:5px}
.hero p{color:#adbed2;margin:0;font-size:14px;max-width:65%;text-shadow:0 1px 3px #0c1e2f}
.track{counter-reset:stage;list-style:none;display:flex;margin:0;padding:23px var(--pad) 17px}
.track li{counter-increment:stage;display:flex;align-items:center;color:#a4b4c8;font-size:14px;flex:auto}
.track li::before{content:counter(stage);display:grid;place-items:center;font-size:12px;font-weight:700;width:25px;height:25px;border:1px solid #3c4c60;border-radius:50%;margin-right:9px}
.track li:last-child{flex:none}
.track li:not(:last-child)::after{content:'';height:1px;flex:1;background:#304054;margin:0 clamp(9px,1.2vw,24px)}
.track li:first-child{color:var(--accent);font-weight:700}
.track li:first-child::before{background:#163d3c;color:var(--accent);border-color:#41998d;box-shadow:0 0 0 4px #53edd208}
.editor form{padding:0 var(--pad) var(--pad)}
.editor textarea{height:clamp(162px,22vh,287px);border-radius:10px;margin:2px 0 18px;padding:18px}
#counter{font-size:12px;font-variant-numeric:tabular-nums}
.submit .go i{margin:0 0 0 14px;font-size:19px}
.submit small i{margin-right:6px;font-size:16px}
.cap h2,.telemetry h2{margin:0}
.archive{padding-block:21px}.archive .cap{margin-bottom:17px}
.empty{display:flex;align-items:center;min-height:72px;border-top:1px solid var(--rule);padding:17px 0 0;color:#d4dfed;font-size:14px}
.empty small{display:block;margin-top:2px}.empty i{font-size:24px;margin:0 16px 0 2px}
.history{display:flex;align-items:center;border-top:1px solid var(--rule);padding:13px 0;color:var(--fg);font-size:14px}
.history span{flex:1;min-width:0;white-space:nowrap;text-overflow:ellipsis;overflow:hidden;margin:0 16px}
.connect{padding:0}.connect .cap{padding:20px var(--pad);border-bottom:1px solid var(--rule)}
.local,.services,.connecthelp{padding:21px var(--pad);border-bottom:1px solid var(--rule)}
.local{background:linear-gradient(100deg,#16313b50,transparent)}
.provider{font-size:14px}.provider i{font-size:20px;margin-right:12px}
strong.provider{font-size:16px;letter-spacing:-.3px}strong.provider i{font-size:24px}
#model-test select{display:block;width:100%;margin:15px 0 11px}
.test{border-color:#326259;background:#163837;color:#8af5df;justify-content:center;width:100%;min-height:43px}
.test:hover{background:#1d4543;border-color:#51aa9c}
#test-tip{margin:10px 0 0;font-size:12px}
#empty-model{display:block;margin-top:16px}
.services{padding-bottom:12px}.services .eyebrow{margin:0 0 7px}.provider-row{padding:11px 0}
.provider-row+.provider-row{border-top:1px solid #213041}
.off,.available{display:flex;align-items:center;font-size:13px}.off::before,.available::before{content:'';width:6px;height:6px;border-radius:50%;background:#536378;margin-right:8px}.available::before{background:var(--accent)}
.connecthelp{border:0;padding-block:17px}.connecthelp summary{color:#bcd2e2;font-size:14px;list-style:none;font-weight:400}
.connecthelp summary::after{content:'+';float:right;font-size:20px;line-height:1}.connecthelp[open] summary::after{content:'−'}
.connecthelp summary:hover{color:var(--accent)}
.telemetry{margin-top:var(--gap);padding-block:20px}.telemetry .line{margin-bottom:17px}.telemetry .tools small{font-size:12px}
#signals{display:grid;grid-template-columns:repeat(4,minmax(0,1fr))}
#signals>div{min-width:0;padding:1px 18px 0 22px;border-left:1px solid var(--rule);font-size:14px}
#signals>div:first-child{padding-left:0;border-left:0}#signals small{display:block;overflow-wrap:anywhere;margin-top:3px}
footer{text-align:center;font-size:12px;margin-top:18px;color:#8396ad}footer span{margin:0 7px}
@media(max-height:960px) and (min-width:961px){
 .bar{height:74px}.hero{padding-block:23px}.editor textarea{height:clamp(155px,20.5vh,200px)}
 main{padding-top:24px}.track{padding-block:21px 13px}
}
@media(max-width:1100px){
 :root{--gap:16px}main,.bar{width:95%}.grid{grid-template-columns:minmax(0,1fr) 335px}
 .hero p{max-width:74%}.hero::before{width:46%;--fade-start:clamp(0px,455px - 117.39%,30%);background-position:59% 60%}.toptools>*+*{margin-left:15px}
}
@media(max-width:880px){
 :root{--pad:21px}main,.bar{width:93%}.grid{grid-template-columns:1fr}
 .stack{display:contents}.archive{order:3}aside{order:2}.device{display:none}
 #signals{grid-template-columns:repeat(2,minmax(0,1fr));gap:13px 0}#signals>div:nth-child(odd){border:0;padding-left:0}
 #guide>div{right:-76px}.bar{height:72px}
}
@media(max-width:600px){
 :root{--pad:16px;--gap:14px}main{padding-top:16px}section{border-radius:12px}
 .hero{padding-block:20px}.hero p{font-size:13px;max-width:81%}.hero::before{width:47%;opacity:.48}
 .version{display:none}.logo{font-size:19px}.logo img{width:40px;height:40px;margin-right:6px}
 .toptools>*+*{margin-left:12px}.toptools .ico{display:none}#guide summary,.toptools button.quiet{font-size:12px}
 #guide>div{position:fixed;left:4%;top:64px;right:auto}.toptools button.quiet{padding-inline:8px}
 .track{padding-block:17px 9px}.track li{font-size:12px}.track li::before{font-size:10px;width:17px;height:17px;margin-right:4px}
 .track li:not(:last-child)::after{margin:0 5px}.editor textarea{font-size:16px;height:183px;margin-bottom:14px;padding:13px}
 .submit small{font-size:12px}.submit button{padding-inline:12px}.submit .go i{margin-left:7px}
 .empty i{display:none}.empty small{font-size:12px}h2{font-size:17px}.archive{padding-block:17px}
 .telemetry .tools{margin:0;justify-content:space-between;flex:1;min-width:225px}.telemetry .tools>*{margin:0}
 .connect .cap{padding-block:15px}.local,.services{padding-top:16px}
 #signals>div{padding:0 5px 0 12px}footer{font-size:11px}
}
@media(max-width:385px){.track li::before,.submit small .ico,.toptools button#replay i{display:none}.logo img{width:31px;height:31px}.logo{font-size:17px}.toptools>*+*{margin-left:9px}.submit small{max-width:40%}}
"""
STYLE += "".join(".i%d{background-position:%s%% 0}" % (i,100*i/23) for i in range(21))
STYLE += """
#guide summary::-webkit-details-marker,.connecthelp summary::-webkit-details-marker{display:none}
.hero{padding:22px var(--pad)}
.connecthelp{padding:17px var(--pad)}.telemetry{padding:17px var(--pad) 20px}
.archive{padding:19px var(--pad)}.empty{min-height:65px;padding:14px 0 0}
#connection-message{margin-bottom:0}
@media(min-width:881px){
 .emptydesk aside{align-self:stretch;display:flex}
 .emptydesk .connect,.emptydesk .services,.emptydesk .provider-row{display:flex;flex:1;flex-direction:column}
 .emptydesk .provider-row{justify-content:center;flex:auto}
}
@media(min-width:961px) and (max-height:960px){
 .hero{padding:19px var(--pad)}.editor form{padding-bottom:23px}
 .track{padding:20px var(--pad) 12px}.editor textarea{height:clamp(140px,19vh,185px)}
 .archive{padding:17px var(--pad)}.archive .cap{margin-bottom:12px}.telemetry .line{margin-bottom:13px}
}
@media(min-width:881px) and (max-height:810px){
 .bar{height:62px}main{padding-top:16px}:root{--gap:16px}
 .hero{padding:15px var(--pad)}.hero h1{font-size:25px}
 .editor textarea{margin-bottom:13px;height:144px}.editor form{padding-bottom:17px}
 .track{padding:15px var(--pad) 7px}.archive{padding:15px var(--pad)}
 .local,.services{padding-top:16px}.connect .cap{padding-block:16px}.provider-row{padding:9px 0}
 .telemetry{padding:13px var(--pad)}.telemetry .line{margin-bottom:10px}
}
@media(max-width:600px){.hero::before{opacity:.32;--fade-start:0%;background-position:57% 68%}.hero p{max-width:94%}.editor textarea{height:162px}}
"""
