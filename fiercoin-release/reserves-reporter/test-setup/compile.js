const fs=require('fs'),solc=require('solc');
const i=JSON.parse(fs.readFileSync(process.argv[2]));
i.settings.outputSelection={'*':{'*':['abi','evm.bytecode.object']}};
const o=JSON.parse(solc.compile(JSON.stringify(i)));
const bad=(o.errors||[]).filter(e=>e.severity==='error'); if(bad.length){console.error(bad);process.exit(1)}
for(const f in o.contracts) if(o.contracts[f].WrappedFierCoin){const c=o.contracts[f].WrappedFierCoin;fs.writeFileSync(process.argv[3],JSON.stringify({abi:c.abi,bytecode:'0x'+c.evm.bytecode.object}));console.log('ok',c.evm.bytecode.object.length/2)}
