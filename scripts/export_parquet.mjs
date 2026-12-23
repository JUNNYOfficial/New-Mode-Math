import { createReadStream, mkdirSync, renameSync, statSync, writeFileSync, mkdtempSync, rmSync, existsSync, readdirSync, rmdirSync } from 'node:fs'
import { createGunzip, gzipSync, gunzipSync } from 'node:zlib'
import { createInterface } from 'node:readline'
import { createHash } from 'node:crypto'
import { join, dirname, resolve } from 'node:path'
import { ParquetWriter } from 'hyparquet-writer'
import { fileWriter } from 'hyparquet-writer/src/node.js'
import { asyncBufferFromFile, parquetMetadataAsync, parquetReadObjects } from 'hyparquet'

const [input, requestedOutput, ...args] = process.argv.slice(2)
const includeDeps = args.includes("--include-deps")
const legacySchema = args.includes("--legacy-schema")
const traceColumns = ['tactics','premises','proof_states','proof_steps']
const only = args.filter(a => !["--include-deps", "--legacy-schema"].includes(a))
if (!input || !requestedOutput) throw Error('Usage: node export.mjs processed_dir output_dir [source ...]')
const fs = await import('node:fs/promises')
const columns = ['id','prover','dataset','theorem_name','statement','statement_nl','proof','imports','source','license','assertion_type','proof_len','num_steps','field']
if (includeDeps) columns.push("deps", "deps_status")
if (!legacySchema) columns.push(...traceColumns)
const ints = new Set(['proof_len','num_steps'])
const schema = [{ name:'schema', num_children:columns.length }, ...columns.map(name => ints.has(name) ?
  {name, type:'INT64', repetition_type:'OPTIONAL'} :
  {name, type:'BYTE_ARRAY', converted_type:'UTF8', repetition_type:'OPTIONAL'})]
// Never overwrite a released or previous successful export. Stage files beside
// the destination, and publish only after all read-back checks pass.
const destination = resolve(requestedOutput)
if (existsSync(destination) && readdirSync(destination).length) throw Error('output directory is not empty')
mkdirSync(dirname(destination),{recursive:true})
const output = mkdtempSync(join(dirname(destination), '.parquet-stage-'))
process.on('exit', () => { if (existsSync(output)) rmSync(output,{recursive:true,force:true}) })
// Match src.processed.collect: prefer plain JSONL, combine contiguous shards,
 // and reject whole-file/shard conflicts rather than double-counting.
const groups=new Map()
for(const basename of (await fs.readdir(input)).sort()){
  const match=/^(.+)\.jsonl(?:\.part([0-9]{4,}))?(?:\.gz)?$/.exec(basename)
  if(!match || !(await fs.stat(join(input,basename))).isFile())continue
  const [,name,part]=match
  if(!groups.has(name))groups.set(name,{whole:null,shards:new Map()})
  const group=groups.get(name)
  if(part===undefined){
    if(group.whole===null || !basename.endsWith('.gz'))group.whole=basename
  }else{
    const number=Number(part)
    if(group.shards.has(number))throw Error(name+' duplicate shard')
    group.shards.set(number,basename)
  }
}
const sources=[]
for(const name of [...groups.keys()].sort()){
  if(only.length&&!only.includes(name))continue
  const {whole,shards}=groups.get(name)
  if(name==='all'||(whole&&shards.size))throw Error(name+' reserved name or shard conflict')
  const files=whole?[whole]:Array.from({length:shards.size},(_,i)=>{
    if(!shards.has(i))throw Error(name+' missing shard '+i)
    return shards.get(i)
  })
  sources.push([name,files])
}
if(!sources.length)throw Error('No processed datasets found')
const config = {schema, codec:'GZIP', compressors:{GZIP: bytes=>gzipSync(bytes,{level:6})}, createdBy:'New-Mode-Math hyparquet-writer 0.18.12', offsetIndex:false, statistics:false}
function writer(path) {return new ParquetWriter({writer:fileWriter(path),...config})}
function normalize(r) {
  if (legacySchema && traceColumns.some(key => r[key] != null)) throw Error('legacy schema would discard trace data')

  return columns.map(key=>{
    const value = r[key]
    if (value === null || value === undefined) return null
    if (traceColumns.includes(key)) {
      if (!Array.isArray(value)) throw Error(key+' is not an array')
      return JSON.stringify(value)
    }
    if (key === 'source'  || key === 'imports' || key === 'deps') return typeof value === 'string' ? value : JSON.stringify(value)
    if (ints.has(key)) { if (!Number.isSafeInteger(value)) throw Error(key+' invalid integer'); return value }
    if (typeof value !== 'string') throw Error(key+' is not string')
    return value
  })
}
function toColumns(rows) {return columns.map((name,i)=>({name,data:rows.map(r=>ints.has(name)&&r[i]!=null?BigInt(r[i]):r[i])}))}
function hashRows(hash,rows) { for(const row of rows) hash.update(JSON.stringify(row)+'\n') }
async function readCheck(path,expected,hashValue) {
  const f=await asyncBufferFromFile(path), m=await parquetMetadataAsync(f)
  if (Number(m.num_rows)!==expected) throw Error(path+' count')
  if(JSON.stringify(m.schema.slice(1).map(c=>c.name))!==JSON.stringify(columns)) throw Error(path+' schema')
  let start=0,hash=createHash('sha256')
  for(const group of m.row_groups){
    const end=start+Number(group.num_rows)
    const rows=await parquetReadObjects({file:f,metadata:m,rowStart:start,rowEnd:end,compressors:{GZIP:gunzipSync}})
    if(rows.length!==end-start) throw Error(path+' read count')
    hashRows(hash,rows.map(r=>columns.map(c=>typeof r[c]==='bigint'?Number(r[c]):r[c]??null)))
    start=end
  }
  if(start!==expected || hash.digest('hex')!==hashValue) throw Error(path+' data mismatch')
}
let all=writer(join(output,'all.parquet')),allHash=createHash('sha256'),total=0
const info={corpus_kind:'full_archive',training_partitions:'data/splits/meta.json',usage_note:'Full archive includes benchmark/quarantine; use data/splits/train-*.jsonl.gz for training.',description:'Unified formal mathematics corpus',license:"mixed (see per-record license and SOURCES.md)",total_num_rows:0,splits:{},combined:{file_name:'all.parquet',num_examples:0,local_only:true},format:'parquet',compression:'GZIP'}
for(const [name,files] of sources){
  let part=0, current, filePath, partRows=0, numRows=0, partHash, sourceHash=createHash('sha256'), parts=[]
  function openPart(){filePath=join(output,name+'-'+String(part).padStart(3,'0')+'.parquet'); current=writer(filePath);partRows=0;partHash=createHash('sha256')}
  async function closePart(){
    await current.finish();let digest=partHash.digest('hex')
    await readCheck(filePath,partRows,digest)
    parts.push({file_name:filePath.split('/').at(-1),num_examples:partRows,bytes:statSync(filePath).size,content_sha256:digest})
    console.log(name,part,partRows,statSync(filePath).size,'verified');part++
  }
  openPart()
  let rows=[],size=0
  async function flush(){
    if(!rows.length)return
    const data=toColumns(rows)
    await current.write({columnData:data,rowGroupSize:4096})
    await all.write({columnData:data,rowGroupSize:4096})
    hashRows(partHash,rows);hashRows(sourceHash,rows);hashRows(allHash,rows)
    partRows+=rows.length;numRows+=rows.length;total+=rows.length;rows=[];size=0
    if(statSync(filePath).size>=4_500_000){await closePart();current=null}
  }
  for(const file of files){
    const source=createReadStream(join(input,file))
    const stream=file.endsWith('.gz')?source.pipe(createGunzip()):source
    for await(const line of createInterface({input:stream,crlfDelay:Infinity})){
    if(!line.trim())continue
    if(!current)openPart()
    rows.push(normalize(JSON.parse(line)));size+=Buffer.byteLength(line)
    if(rows.length>=4096||size>=3_000_000)await flush()
    }
  }
  if(rows.length){if(!current)openPart();await flush()}
  if(current)await closePart()
  if(parts.length===1){let p=parts[0],name2=name+'.parquet';renameSync(join(output,p.file_name),join(output,name2));p.file_name=name2}
  info.splits[name]={...(parts.length===1?{file_name:parts[0].file_name}:{file_names:parts.map(p=>p.file_name)}),num_examples:numRows,parts,content_sha256:sourceHash.digest('hex')}
}
await all.finish()
const digest=allHash.digest('hex')
await readCheck(join(output,'all.parquet'),total,digest)
info.total_num_rows=info.combined.num_examples=total
info.combined.content_sha256=digest
if (!legacySchema) info.lean_trace_encoding = 'JSON arrays in nullable UTF8 columns; null = unavailable'
if (includeDeps) info.deps_encoding = 'JSON array of source labels; null = unknown; deps_status is evidence'
writeFileSync(join(output,'dataset_info.json'),JSON.stringify(info,null,2)+'\n')
const verifiedBytes = statSync(join(output,'all.parquet')).size
if (existsSync(destination)) rmdirSync(destination) // refuses nonempty destinations
renameSync(output,destination)
console.log('verified entire combined file',total,verifiedBytes)
