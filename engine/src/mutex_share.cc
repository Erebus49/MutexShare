// Optional RTLIL sharing pass for combinational, defined binary designs.
// Run after proc and opt_clean. No reliance on Verilog names or generator comments.
#include "kernel/yosys.h"
#include "kernel/celltypes.h"
#include "kernel/sigtools.h"
#include "closure.h"
#include <algorithm>
#include <fstream>
#include <map>
#include <set>
#include <tuple>
#include <vector>

USING_YOSYS_NAMESPACE
PRIVATE_NAMESPACE_BEGIN

using Sig = RTLIL::SigSpec;
using Bit = RTLIL::SigBit;
using Shape = std::vector<int>;
using Weight = ms::Closure::Weight;
using Path = std::vector<std::pair<Cell*,int>>;
struct Options {
    bool guard_only = false, local = false;
    bool tap=false, partial=false, timed=false;
    std::string profile;
    std::vector<IdString> late;
};
struct Region {
    Cell *root = nullptr;
    std::map<Sig,std::vector<Path>> leaves;
    int paths=0;
};
struct Expr {
    Shape shape; // {0} for add/sub, {1 or 2, widths...} for unsigned/signed products
    std::vector<Sig> pos, neg;
    int width;
    bool mul() const { return shape[0]!=0; }
    bool sign() const { return shape[0]==2; }
};
struct Worker {
    Module *m;
    SigMap map;
    CellTypes &ct;
    const Options &opt;
    std::map<Bit,int> loads, drivers;
    std::set<Bit> pinned, late;
    std::map<Sig,Cell*> producer;
    std::map<Cell*,std::vector<Sig>> arms;
    std::vector<Region> regions;
    std::map<Sig,Expr> expressions;
    std::map<std::pair<Cell*,int>,Sig> conditions;
    std::set<Sig> moved;
    int multi=0, rewritten=0, shared=0, blocked=0;

    Worker(Module *mod, CellTypes &types, const Options &options)
        : m(mod), map(mod), ct(types), opt(options) {}

    Sig port(Cell *c, IdString k) { return map(c->getPort(k)); }
    Cell *driver(const Sig &sig) const {
        auto it=producer.find(sig);
        return it==producer.end() ? nullptr : it->second;
    }
    bool covered(const Sig &sig, int uses) {
        for (Bit bit : sig)
            if (!bit.wire || pinned.count(bit) || drivers[bit]!=1 || loads[bit]!=uses) return false;
        return true;
    }
    bool touches(const Sig &s, const std::set<Bit> &bits) const {
        for (Bit b : s) if (b.wire && bits.count(b)) return true;
        return false;
    }
    void index() {
        for (auto id : opt.late) {
            Wire *w=m->wire(id);
            if (w) for (Bit b : map(w)) if (b.wire) late.insert(b);
        }
        for (Wire *w : m->wires()) {
            const bool keep=w->get_bool_attribute(ID::keep);
            if (!w->port_id && !keep) continue;
            for (Bit b : map(w)) if (b.wire) {
                if (w->port_input) ++drivers[b];
                if (w->port_output || keep) pinned.insert(b);
                if (keep) kept.insert(b);
            }
        }
        for (Cell *c : m->cells()) {
            for (auto &conn : c->connections()) {
                const bool in=ct.cell_input(c->type,conn.first);
                const bool out=ct.cell_output(c->type,conn.first);
                for (Bit b : map(conn.second)) if (b.wire) {
                    if (in) ++loads[b];
                    if (out) ++drivers[b];
                    if ((!in && !out) || (in && out)) pinned.insert(b);
                }
            }
        }
        for (Cell *c : m->cells()) {
            if (!c->type.in(ID($mux),ID($pmux),ID($add),ID($sub),ID($mul),
                            ID($eq),ID($logic_not),ID($not))) continue;
            Sig y=port(c,ID::Y);
            bool ok=!y.empty() && GetSize(y)<=4096 && !c->has_keep_attr();
            for (Bit b : y) if (!b.wire || drivers[b]!=1) ok=false;
            if (ok) producer[y]=c;
        }
        // Case decoding produced by proc often adds one comparator or inverter.
        const std::set<Bit> raw_late=late;
        for (auto &it : producer) {
            auto c=it.second;
            if (!c->type.in(ID($eq),ID($logic_not),ID($not))) continue;
            if (touches(port(c,ID::A),raw_late) ||
                (c->hasPort(ID::B) && touches(port(c,ID::B),raw_late)))
                for (Bit b : it.first) late.insert(b);
        }
        for (auto &it : producer) {
            auto c=it.second;
            if (!c->type.in(ID($mux),ID($pmux))) continue;
            Sig s=port(c,ID::S), a=port(c,ID::A), b=port(c,ID::B);
            const int width=GetSize(it.first);
            if (touches(s,late)) { ++blocked; continue; }
            // Do not move a mux whose output has a keep attribute. Module
            // output wires by themselves are valid region roots.
            bool preserve=false;
            for (Bit bit : it.first) if (kept.count(bit)) preserve=true;
            if (preserve || GetSize(s)<1 || GetSize(s)>127 ||
                GetSize(a)!=width || GetSize(b)!=width*GetSize(s)) continue;
            auto &branches=arms[c];
            branches.push_back(a);
            for (int j=0;j<GetSize(s);++j) branches.push_back(b.extract(j*width,width));
        }
    }
    std::set<Bit> kept;
    bool inner(const Sig &s) {
        return arms.count(driver(s)) && covered(s,1);
    }
    bool scan(Region &r, Cell *c, Path &path) {
        if (path.size()>=64) return false;
        auto &v=arms.at(c);
        for (int j=0;j<int(v.size());++j) {
            path.emplace_back(c,j);
            if (inner(v[j])) {
                if (!scan(r,driver(v[j]),path)) return false;
            } else {
                if (++r.paths>128) return false;
                r.leaves[v[j]].push_back(path);
            }
            path.pop_back();
        }
        return true;
    }
    void partition() {
        std::set<Cell*> children;
        for (auto &it : arms) for (auto &a : it.second)
            if (inner(a)) children.insert(driver(a));
        // Sort by cell name, independent of the address of a cell.
        std::vector<Cell*> roots;
        for (auto &it : arms) if (!children.count(it.first)) roots.push_back(it.first);
        std::sort(roots.begin(),roots.end(),[](Cell *a, Cell *b){return a->name.str()<b->name.str();});
        for (auto c : roots) {
            Region r;
            r.root=c;
            Path path;
            if (scan(r,c,path)) regions.push_back(std::move(r));
        }
    }
    // Only flatten single-use arithmetic children that retain exactly W bits.
    // A narrower intermediate is an explicit truncation boundary.
    bool collect(Expr &e, Cell *c, bool minus, int depth) {
        if (depth>=32) return false;
        bool sign=c->getParam(ID::A_SIGNED).as_bool();
        if (sign!=c->getParam(ID::B_SIGNED).as_bool()) return false;
        for (IdString id : {ID::A,ID::B}) {
            Sig operand=port(c,id);
            if (operand.empty() || GetSize(operand)>4096) return false;
            bool neg=minus ^ (c->type==ID($sub) && id==ID::B);
            Cell *d=driver(operand);
            bool match=d && (e.mul() ? d->type==ID($mul) &&
                        d->getParam(ID::A_SIGNED).as_bool()==e.sign()
                        : d->type.in(ID($add),ID($sub)));
            if (match && GetSize(operand)==e.width && covered(operand,1)) {
                if (!collect(e,d,neg,depth+1)) return false;
            } else {
                if (!e.mul()) operand.extend_u0(e.width,sign);
                (neg ? e.neg : e.pos).push_back(operand);
                if (e.pos.size()+e.neg.size()>64) return false;
            }
        }
        return true;
    }
    Weight plan() {
        if (opt.guard_only) return 0;
        std::map<Sig,std::map<int,int>> refs;
        for (int r=0; r<int(regions.size()); ++r)
            for (auto &it : regions[r].leaves)
                refs[it.first][r]=int(it.second.size());

        ms::Closure graph;
        std::vector<Sig> names;
        std::map<std::tuple<int,Shape,int>,int> resources;
        for (auto &it : refs) {
            const Sig &s=it.first;
            auto &users=it.second;
            Cell *c=driver(s);
            if (!c || !c->type.in(ID($add),ID($sub),ID($mul))) continue;
            if (opt.local && users.size()!=1) continue;
            int uses=0;
            for (auto &entry : users) uses+=entry.second;
            if (!covered(s,uses)) continue;
            Expr e;
            e.width=GetSize(s);
            e.shape={c->type==ID($mul) ? (c->getParam(ID::A_SIGNED).as_bool()?2:1) : 0};
            if (!collect(e,c,false,0) || e.pos.empty()) continue;
            if (arrival_mode && delay_risk(s,e,users)) {++held;continue;}
            Weight cost=0, extra=0;
            std::vector<std::pair<int,Weight>> positions;
            if (e.mul()) {
                std::stable_sort(e.pos.begin(),e.pos.end(),[](const Sig &a,const Sig &b) {
                    return GetSize(a)<GetSize(b);
                });
                Weight bits=0;
                for (auto &value : e.pos) {
                    e.shape.push_back(GetSize(value));
                    cost+=4*bits*GetSize(value);
                    bits+=GetSize(value);
                }
                extra=std::max<Weight>(0,bits-e.width);
                positions.push_back({0,cost});
            } else {
                // Rough gate cost per full-adder bit. A new operand slot
                // accounts for one more W-bit input mask than output mask.
                for (int i=1;i<int(e.pos.size());++i) positions.push_back({i,5*e.width});
                for (int i=1;i<=int(e.neg.size());++i) positions.push_back({-i,5*e.width});
                extra=Weight(positions.size())*e.width;
                cost=5*extra;
            }
            Weight gain=cost-Weight(users.size())*extra;
            if (gain<=0) continue;
            std::vector<int> needs;
            for (auto &entry : users) for (auto &p : positions) {
                auto key=std::make_tuple(entry.first,e.shape,p.first);
                auto found=resources.emplace(key,-1);
                if (found.second) found.first->second=graph.resource(p.second);
                needs.push_back(found.first->second);
            }
            graph.item(gain,needs);
            names.push_back(s);
            expressions.emplace(s,std::move(e));
        }
        auto result=graph.solve();
        for (int i=0;i<int(names.size());++i) if (result.take[i]) {
            moved.insert(names[i]);
            if (refs.at(names[i]).size()>1) ++multi;
        }
        return result.net;
    }
    Sig fold(std::vector<Sig> v, char op, int width=0, bool sign=false) {
        log_assert(!v.empty());
        while (v.size()>1) {
            std::vector<Sig> next;
            for (size_t i=0;i+1<v.size();i+=2) {
                const Sig &a=v[i], &b=v[i+1];
                if (op=='&') next.push_back(m->And(NEW_ID,a,b));
                else if (op=='|') next.push_back(m->Or(NEW_ID,a,b));
                else {
                    Sig out=m->addWire(NEW_ID,width);
                    if (op=='+') m->addAdd(NEW_ID,a,b,out);
                    else m->addMul(NEW_ID,a,b,out,sign);
                    next.push_back(out);
                }
            }
            if (v.size()%2) next.push_back(v.back());
            v=std::move(next);
        }
        return v.front();
    }
    Sig guard(const std::vector<Path> &paths) {
        std::vector<Sig> ors;
        for (auto &path : paths) {
            std::vector<Sig> ands;
            for (auto &branch : path) {
                auto found=conditions.find(branch);
                if (found==conditions.end()) {
                    Sig s=port(branch.first,ID::S);
                    Sig pred=branch.second ? s.extract(branch.second-1,1) :
                        m->Not(NEW_ID, GetSize(s)==1 ? s : m->ReduceOr(NEW_ID,s));
                    found=conditions.emplace(branch,pred).first;
                }
                ands.push_back(found->second);
            }
            ors.push_back(fold(ands,'&'));
        }
        return fold(ors,'|');
    }
    Sig mask(const Sig &enable,const Sig &value) {
        return m->Mux(NEW_ID,Sig(State::S0,GetSize(value)),value,enable);
    }
    // One active leaf per region for defined mux/pmux behavior. If no
    // member is selected, every operand of this group must evaluate to zero.
    Sig pool_group(const std::vector<Sig> &leaves, const std::map<Sig,Sig> &guards) {
        const Expr &e=expressions.at(leaves.front());
        std::vector<Sig> terms[2];
        for (int side=0;side<2;++side) {
            std::vector<std::map<Sig,std::vector<Sig>>> slots;
            for (auto &leaf : leaves) {
                const Expr &a=expressions.at(leaf);
                const auto &values=side ? a.neg : a.pos;
                if (slots.size()<values.size()) slots.resize(values.size());
                for (size_t j=0;j<values.size();++j)
                    slots[j][values[j]].push_back(guards.at(leaf));
            }
            for (auto &slot : slots) {
                if (slot.size()==1 && slot.begin()->second.size()==guards.size()) {
                    terms[side].push_back(slot.begin()->first);
                } else {
                    std::vector<Sig> parts;
                    for (auto &kv : slot) parts.push_back(mask(fold(kv.second,'|'),kv.first));
                    terms[side].push_back(fold(parts,'|'));
                }
            }
        }
        if (e.mul()) return fold(terms[0],'*',e.width,e.sign());
        Sig pos=fold(terms[0],'+',e.width);
        if (terms[1].empty()) return pos;
        Sig neg=fold(terms[1],'+',e.width);
        Sig result=m->addWire(NEW_ID,e.width);
        m->addSub(NEW_ID,pos,neg,result);
        return result;
    }
    void transform(Region &r) {
        std::map<Shape,std::vector<Sig>> groups;
        for (auto &entry : r.leaves) if (moved.count(entry.first))
            groups[expressions.at(entry.first).shape].push_back(entry.first);
        if (groups.empty() && (!opt.guard_only || r.paths<=2)) return;
        std::vector<Sig> terms;
        std::map<Sig,Sig> guards;
        for (auto &entry : r.leaves) {
            Sig enable=arrival_mode && !opt.guard_only ? timed_guard(entry.second).signal : guard(entry.second);
            guards.emplace(entry.first,enable);
            if (!moved.count(entry.first)) terms.push_back(mask(enable,entry.first));
        }
        for (auto &kv : groups) {
            log_assert(kv.second.size()>=2);
            terms.push_back(pool_group(kv.second,guards));
            ++shared;
        }
        Sig result=fold(terms,'|');
        Sig y=r.root->getPort(ID::Y);
        log_assert(GetSize(result)==GetSize(y));
        m->remove(r.root);
        m->connect(y,result);
        ++rewritten;
    }
    #include "scheduling.inc"
    #include "arrival.inc"
    void run() {
        index();
        partition();
        if (opt.tap || opt.timed) profile();
        if (opt.tap) return;
        Weight estimate=opt.timed ? 0 : plan();
        if (opt.partial) partial_reduce();
        for (auto &r : regions) {
            if (opt.timed) schedule(r); else transform(r);
        }
        if (opt.partial) log("Partial reduction: %d pre-selection operators.\n",partial_ops);
        log("mutex_share %s: regions=%d rewritten=%d moved=%d cross=%d groups=%d late=%d proxy=%lld\n",
            log_id(m),GetSize(regions),rewritten,GetSize(moved),multi,shared,blocked,(long long)estimate);
    }
};

struct MutexSharePass : public Pass {
    MutexSharePass() : Pass("mutex_share","coordinate mutually exclusive sharing across mux trees") {}
    void help() override {
        log("\n    mutex_share [-private | -guard | -partial | -tap | -timed file] [-late wire]... [selection]\n\n");
        log("Pool arithmetic leaves of $mux and $pmux trees. Run after proc and\n");
        log("opt_clean on whole combinational modules. Run opt_clean afterwards.\n");
        log("Assumes binary data and valid one-hot-or-zero $pmux enables.\n\n");
        log("    -private    Do not move results used in multiple regions.\n");
        log("    -guard      Rebuild only selection logic, with no arithmetic sharing.\n");
        log("    -partial    Compute inner terms before sharing the final operation.\n");
        log("    -tap        Add temporary output ports for STA characterization only.\n");
        log("    -timed file Rebuild guard and data trees with pin arrivals in ps.\n");
        log("    -late wire  Leave muxes driven by this wire in place. Recognizes\n");
        log("                one level of case decode. Repeat for several wires.\n\n");
    }
    void execute(std::vector<std::string> args, Design *design) override {
        log_header(design,"Executing MUTEX_SHARE pass.\n");
        Options opt;
        size_t i=1;
        for (;i<args.size();++i) {
            if (args[i]=="-partial") opt.partial=true;
            else if (args[i]=="-tap") opt.tap=true;
            else if (args[i]=="-timed" && i+1<args.size()) {opt.timed=true; opt.profile=args[++i];}
            else if (args[i]=="-private") opt.local=true;
            else if (args[i]=="-guard") opt.guard_only=true;
            else if (args[i]=="-late" && i+1<args.size()) opt.late.push_back(RTLIL::escape_id(args[++i]));
            else break;
        }
        extra_args(args,i,design);
        if (int(opt.local)+opt.guard_only+opt.tap+opt.timed+opt.partial>1) log_cmd_error("Choose one sharing mode.\n");
        CellTypes types(design);
        auto modules=design->selected_whole_modules_warn();
        for (auto m : modules) {
            if (m->has_processes_warn()) continue;
            Worker(m,types,opt).run();
        }
    }
} MutexSharePass;

#include "demand.inc"

struct ArrivalPass : public Pass {
    ArrivalPass():Pass("mutex_arrival","delay-budgeted sharing and arrival-ordered selection") {}
    void help() override {
        log("    mutex_arrival input-delays.txt | -\n");
        log("Use primary input arrivals in ps or '-' for the area-only variant.\n");
    }
    void execute(std::vector<std::string> args,Design *design) override {
        if (args.size()!=2) log_cmd_error("Expected input delays or '-'.\n");
        CellTypes types(design);
        design->scratchpad_set_bool("mutex.short_products",true);
        design->scratchpad_set_bool("mutex.wide",true);
        design->scratchpad_set_bool("mutex.ripple",true);
        design->scratchpad_set_bool("mutex.soft",false);
        for (auto mod:design->selected_whole_modules_warn()) {
            if (mod->get_blackbox_attribute() || mod->has_processes_warn()) continue;
            Options opt;
            Worker w(mod,types,opt);
            w.index();w.partition();w.initialize_arrival(args.at(1));
            bool products=false;
            int wide_feeds=0;
            for (auto c:mod->cells()) {
                if (c->type==ID($mul)) products=true;
                if (c->type.in(ID($add),ID($sub)) && GetSize(c->getPort(ID::Y))>=16)
                    for (auto id:{ID::A,ID::B}) {
                        auto d=w.driver(w.port(c,id));
                        if (d && d->type.in(ID($mux),ID($pmux))) ++wide_feeds;
                    }
            }
            bool simple=!w.area_mode && !products && wide_feeds>=4;
            if (simple) {
                design->scratchpad_set_bool("mutex.soft",true);
                opt.guard_only=true;
            } else w.plan();
            w.dispatch_arrival(simple);
            log("Arrival route: pins=%d held=%d pooled=%d aligned=%d rebuilt=%d soft=%d\n",
                w.measured,w.held,w.pooled_regions,w.term_matches,w.rewritten,int(simple));
        }
    }
} ArrivalPass;
PRIVATE_NAMESPACE_END
