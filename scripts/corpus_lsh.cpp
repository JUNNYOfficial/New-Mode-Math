// Deterministic 16-permutation MinHash LSH with exact shingle Jaccard checks.
// Input: repeated little-endian records (family, prover, partition, rank,
// uint32 count, 16-byte token digest, uint64 guard, sorted uint64 shingles).
// Output: row ordinal, matched ordinal, Jaccard, method, category.
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <vector>
using namespace std;
struct Row { uint8_t family, prover, part, rank; uint32_t count, offset; uint64_t a,b,guard; };
struct Entry { uint64_t key; uint32_t row; };
struct Hit { uint32_t row=UINT32_MAX; double score=0; bool exact=false; };
static uint64_t mix(uint64_t x) {
    x ^= x >> 30; x *= 0xbf58476d1ce4e5b9ULL;
    x ^= x >> 27; x *= 0x94d049bb133111ebULL; return x ^ (x >> 31);
}
int main(int argc,char**argv) {
  if(argc!=5){cerr<<"usage: corpus_lsh input output threshold bucket_cap\n";return 1;}
  double threshold=stod(argv[3]); unsigned cap=stoul(argv[4]);
  if(!(threshold>0 && threshold<=1) || cap<2)return 1;
  ifstream in(argv[1],ios::binary); ofstream out(argv[2]);
  if(!in || !out) return 2;
  vector<Row> rows; vector<uint64_t> features;
  for(;;){
    Row r{}; char h[32]; in.read(h,32);
    if(!in){if(in.gcount()!=0)throw runtime_error("truncated header");break;}
    memcpy(&r.family,h,4); memcpy(&r.count,h+4,4);
    memcpy(&r.a,h+8,8);memcpy(&r.b,h+16,8);memcpy(&r.guard,h+24,8);
    if(features.size()+r.count>UINT32_MAX)throw runtime_error("too many shingles");
    r.offset=features.size();features.resize(features.size()+r.count);
    if(r.count && !in.read((char*)(features.data()+r.offset),8ULL*r.count))throw runtime_error("truncated features");
    rows.push_back(r);
  }
  cerr<<"rows "<<rows.size()<<", shingles "<<features.size()<<"\n";
  vector<Hit> eval(rows.size()),peer(rows.size());
  auto higher=[&](uint32_t a,uint32_t b){return rows[a].rank>rows[b].rank || (rows[a].rank==rows[b].rank && a<b);};
  auto eval_priority=[&](uint32_t a){return rows[a].part>=3?2:1;};
  auto put=[&](Hit &h,uint32_t b,double score,bool exact,bool held){
    if(h.row==UINT32_MAX || (held && eval_priority(b)>eval_priority(h.row)) ||
       ((!held || eval_priority(b)==eval_priority(h.row)) &&
        (exact>h.exact || (exact==h.exact && (score>h.score || (score==h.score && higher(b,h.row)))))))
      h={b,score,exact};
  };
  auto match=[&](uint32_t a,uint32_t b,double score,bool exact){
    auto A=rows[a],B=rows[b];
    if(A.family!=B.family)return;
    if(A.part==0 && B.part!=0)put(eval[a],b,score,exact,true);
    else if(B.part==0 && A.part!=0)put(eval[b],a,score,exact,true);
    else if(A.part==0 && B.part==0 && A.prover==B.prover){
      if(higher(a,b))put(peer[b],a,score,exact,false);
      else put(peer[a],b,score,exact,false);
    }
  };
  vector<uint32_t> order(rows.size());iota(order.begin(),order.end(),0);
  sort(order.begin(),order.end(),[&](uint32_t a,uint32_t b){
    const Row &x=rows[a],&y=rows[b];
    if(x.family!=y.family)return x.family<y.family;
    if(x.a!=y.a)return x.a<y.a;
    if(x.b!=y.b)return x.b<y.b;
    return a<b;
  });
  uint64_t exact_groups=0;
  for(size_t i=0;i<order.size();){
    size_t j=i+1;auto r=rows[order[i]];
    while(j<order.size()&&rows[order[j]].family==r.family&&rows[order[j]].a==r.a&&rows[order[j]].b==r.b)++j;
    if(j-i>1){
      exact_groups++; uint32_t best_eval=UINT32_MAX;
      array<uint32_t,256> best;best.fill(UINT32_MAX);
      for(size_t k=i;k<j;k++){
        auto id=order[k];auto v=rows[id];
        if(v.part){if(best_eval==UINT32_MAX||eval_priority(id)>eval_priority(best_eval)||(eval_priority(id)==eval_priority(best_eval)&&higher(id,best_eval)))best_eval=id;}
        else if(best[v.prover]==UINT32_MAX||higher(id,best[v.prover]))best[v.prover]=id;
      }
      for(size_t k=i;k<j;k++){auto id=order[k];auto v=rows[id];if(v.part)continue;
        if(best_eval!=UINT32_MAX)match(id,best_eval,1,true);
        if(best[v.prover]!=id)match(id,best[v.prover],1,true);
      }
    }
    i=j;
  }
  vector<Entry> entries;entries.reserve(rows.size()*8);
  for(uint32_t id=0;id<rows.size();id++){
    const Row &r=rows[id];if(r.count<8)continue;
    array<uint64_t,16> mins;mins.fill(UINT64_MAX);
    for(uint32_t k=0;k<r.count;k++){
      auto x=features[r.offset+k];
      for(unsigned m=0;m<16;m++)mins[m]=min(mins[m],mix(x^(0x9e3779b97f4a7c15ULL*(m+1))));
    }
    for(unsigned m=0;m<8;m++){
      uint64_t key=mix(mins[2*m])^mix(mins[2*m+1]+0x1234ULL)^mix(r.guard)^mix((uint64_t(r.family)<<8)|m);
      entries.push_back({key,id});
    }
  }
  cerr<<"LSH entries "<<entries.size()<<"\n";
  sort(entries.begin(),entries.end(),[](auto a,auto b){return a.key<b.key||(a.key==b.key&&a.row<b.row);});
  uint64_t skipped=0,skipped_entries=0,comparisons=0,matched=0;
  for(size_t i=0;i<entries.size();){
    size_t j=i+1;while(j<entries.size()&&entries[j].key==entries[i].key)++j;
    if(j-i>cap){skipped++;skipped_entries+=j-i;i=j;continue;}
    for(size_t k=i;k<j;k++)for(size_t l=k+1;l<j;l++){
      auto a=entries[k].row,b=entries[l].row; if(a==b)continue;
      const auto &A=rows[a],&B=rows[b];
      if(A.family!=B.family||A.guard!=B.guard||(A.part&&B.part)||(!A.part&&!B.part&&A.prover!=B.prover))continue;
      if(A.a==B.a&&A.b==B.b)continue;
      if(double(min(A.count,B.count))/max(A.count,B.count)<threshold)continue;
      comparisons++;
      auto x=features.begin()+A.offset,y=features.begin()+B.offset;
      auto xe=x+A.count,ye=y+B.count;unsigned common=0;
      while(x!=xe&&y!=ye){if(*x==*y){common++;++x;++y;}else if(*x<*y)++x;else ++y;}
      double score=double(common)/(A.count+B.count-common);
      if(score>=threshold){matched++;match(a,b,score,false);}
    }
    i=j;
  }
  uint64_t e=0,p=0;
  for(uint32_t i=0;i<rows.size();i++){
    if(eval[i].row!=UINT32_MAX){auto h=eval[i];out<<i<<'\t'<<h.row<<'\t'<<h.score<<'\t'<<(h.exact?"exact":"near")<<"\tevaluation\n";e++;}
    if(peer[i].row!=UINT32_MAX){auto h=peer[i];out<<i<<'\t'<<h.row<<'\t'<<h.score<<'\t'<<(h.exact?"exact":"near")<<"\ttraining\n";p++;}
  }
  cerr<<"exact_groups "<<exact_groups<<" skipped_buckets "<<skipped<<" skipped_entries "<<skipped_entries<<" comparisons "<<comparisons<<" matched_comparisons "<<matched<<" evaluation_hits "<<e<<" training_hits "<<p<<"\n";
  return out?0:3;
}
