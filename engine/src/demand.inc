// Scope: binary combinational logic, with zero/one-hot $pmux controls.
// Compute an over-approximation of every use of an internal arithmetic value.
// Never rewrite live outputs, kept nodes, or signals feeding unknown cells.
#include "predicate.h"

struct DemandBinder {
    Worker &w;
    Module *m;
    ms::Predicates p;
    std::map<Bit,int> inputs;
    std::vector<Bit> bits;
    std::map<Bit,Cell*> source;
    std::map<Cell*,int> needs;
    std::queue<Cell*> queue;
    std::map<int,Sig> emitted;
    struct Product {Cell *c; Sig a,b,y; int need; bool sign;};
    struct Bundle {
        std::vector<Product> ops;
        int need=0, na=0, nb=0, width=0;
        std::vector<std::pair<Sig,int>> selects[2];
    };
    std::vector<Bundle> groups;
    int before=0, saved=0, fanout=0, selected=0;
    DemandBinder(Worker &worker):w(worker),m(worker.m) {}
    bool primary(const Sig &s) const {
        for (Bit b:s) {
            if (b.wire) { if (!inputs.count(b)) return false; }
            else if (b!=State::S0 && b!=State::S1) return false;
        }
        return true;
    }
    int literal(Bit b) {return b.wire ? p.input(inputs.at(b)) : int(b==State::S1);}
    // Decode only functions of undriven-by-logic, primary input bits.
    // Unrecognized enables are treated as potentially true on both arms.
    int control(Bit bit) {
        if (primary(bit)) return literal(bit);
        auto c=w.driver(bit);
        if (!c || !c->type.in(ID($eq),ID($logic_not),ID($not))) return -1;
        auto a=w.port(c,ID::A);
        if (!primary(a) || GetSize(a)>64) return -1;
        if (c->type==ID($not))
            return GetSize(a)==1 ? p.invert(literal(a[0])) : -1;
        if (c->type==ID($logic_not)) {
            int x=0;
            for (Bit b:a) x=p.either(x,literal(b));
            return p.invert(x);
        }
        auto b=w.port(c,ID::B);
        if (!primary(b) || GetSize(a)!=GetSize(b)) return -1;
        int x=1;
        for (int i=0;i<GetSize(a);++i)
            x=p.both(x,p.invert(p.apply(2,literal(a[i]),literal(b[i]))));
        return x;
    }
    void require(const Sig &s,int cond) {
        if (!cond) return;
        std::set<Cell*> seen;
        for (Bit b:s) {
            auto it=source.find(b);
            if (it==source.end() || !seen.insert(it->second).second) continue;
            auto c=it->second;
            int x=p.either(needs[c],cond);
            if (x!=needs[c]) {
                needs[c]=x;
                queue.push(c);
            }
        }
    }
    static bool traversable(Cell *c) {
        return c->type.in(ID($mux),ID($pmux),ID($add),ID($sub),ID($mul)) &&
               !c->has_keep_attr();
    }
    void propagate() {
        std::vector<Wire*> ports;
        for (Wire *wire:m->wires()) if (wire->port_input) ports.push_back(wire);
        std::sort(ports.begin(),ports.end(),[](Wire *a, Wire *b){return a->port_id<b->port_id;});
        for (auto wire:ports) for (auto b:w.map(wire)) if (b.wire && w.drivers[b]==1 && !inputs.count(b)) {
            inputs[b]=int(bits.size());
            bits.push_back(b);
        }
        std::vector<Cell*> cells;
        for (Cell *c:m->cells()) {
            cells.push_back(c);
            if (traversable(c)) for (Bit b:w.port(c,ID::Y)) if (b.wire) {
                if (w.drivers[b]!=1) throw ms::BudgetExceeded{};
                source[b]=c;
            }
        }
        for (Bit b:w.pinned) require(b,1);
        for (Cell *c:cells) {
            if (!traversable(c)) {
                for (auto &kv:c->connections())
                    if (!w.ct.cell_output(c->type,kv.first) || w.ct.cell_input(c->type,kv.first))
                        require(w.map(kv.second),1);
            } else if (c->type.in(ID($mux),ID($pmux))) require(w.port(c,ID::S),1);
        }
        // Each transfer is monotone. OR at fanout joins, AND at mux arms.
        while (!queue.empty()) {
            p.charge();
            auto c=queue.front();queue.pop();
            auto a=w.port(c,ID::A), b=w.port(c,ID::B);
            int d=needs[c];
            if (!c->type.in(ID($mux),ID($pmux))) {
                require(a,d);require(b,d);
                continue;
            }
            auto s=w.port(c,ID::S);
            int width=GetSize(a);
            if (GetSize(s)>127 || GetSize(b)!=width*GetSize(s)) {
                require(a,d);require(b,d);continue;
            }
            int fallback=d;
            for (int i=0;i<GetSize(s);++i) {
                int f=control(s[i]);
                require(b.extract(i*width,width),f<0 ? d : p.both(d,f));
                if (f>=0) fallback=p.both(fallback,p.invert(f));
            }
            require(a,fallback);
        }
    }
    // Treat two operators as incompatible if a single assignment requires both.
    // Prefer larger multipliers first and minimize operand widening on merges.
    void plan() {
        std::vector<Product> ops;
        for (Cell *c:m->cells()) if (c->type==ID($mul) && traversable(c)) {
            ++before;
            if (needs[c]<2) continue;
            auto a=w.port(c,ID::A), b=w.port(c,ID::B), y=w.port(c,ID::Y);
            if (!primary(a)||!primary(b)||a.is_fully_const()||b.is_fully_const()) continue;
            if (!GetSize(y) || std::max({GetSize(a),GetSize(b),GetSize(y)})>256) continue;
            bool sign=c->getParam(ID::A_SIGNED).as_bool();
            if (sign!=c->getParam(ID::B_SIGNED).as_bool()) continue;
            if (GetSize(a)>GetSize(b)) std::swap(a,b);
            ops.push_back({c,a,b,y,needs[c],sign});
            if (ops.size()>128) throw ms::BudgetExceeded{};
        }
        std::sort(ops.begin(),ops.end(),[](const Product &a, const Product &b){
            int x=GetSize(a.a)*GetSize(a.b), y=GetSize(b.a)*GetSize(b.b);
            return x!=y ? x>y : a.c->name.str()<b.c->name.str();
        });
        for (auto op:ops) {
            int best=-1, profit=0;
            bool flip=false;
            for (int i=0;i<GetSize(groups);++i) {
                auto &g=groups[i];
                if (g.ops[0].sign!=op.sign || p.both(op.need,g.need)) continue;
                for (bool swap:{false,true}) {
                    auto &a=swap?op.b:op.a, &b=swap?op.a:op.b;
                    int na=std::max(g.na,GetSize(a)),nb=std::max(g.nb,GetSize(b));
                    int score=4*(g.na*g.nb+GetSize(a)*GetSize(b)-na*nb);
                    if (score<=0) continue;
                    for (auto &q:g.ops) {
                        if (q.a==a) score+=GetSize(a);
                        if (q.b==b) score+=GetSize(b);
                    }
                    if (score>profit) {profit=score; best=i; flip=swap;}
                }
            }
            if (best<0) {best=GetSize(groups);groups.emplace_back();}
            auto &g=groups[best];
            if (flip) std::swap(op.a,op.b);
            g.ops.push_back(op);
            g.na=std::max(g.na,GetSize(op.a));
            g.nb=std::max(g.nb,GetSize(op.b));
            g.width=std::max(g.width,GetSize(op.y));
            g.need=p.either(g.need,op.need);
        }
        for (auto &g:groups) if (g.ops.size()>1) {
            ++selected;
            saved+=GetSize(g.ops)-1;
            for (auto &op:g.ops) {
                bool multi=false;
                for (Bit b:op.y) if (w.loads[b]>1) multi=true;
                if (multi) ++fanout;
            }
            for (int side=0;side<2;++side) {
                std::map<Sig,int> by_value;
                for (auto &op:g.ops) {
                    auto value=side?op.b:op.a;
                    value.extend_u0(side?g.nb:g.na,op.sign);
                    by_value[value]=p.either(by_value[value],op.need);
                }
                for (auto &entry:by_value) {
                    int off=p.both(g.need,p.invert(entry.second));
                    int enable=p.distinguish(entry.second,off);
                    if (p.both(off,enable) || p.both(entry.second,p.invert(enable)))
                        throw ms::BudgetExceeded{};
                    g.selects[side].emplace_back(entry.first,enable);
                }
            }
        }
    }
    Sig emit(int id) {
        if (id<2) return Sig(id ? State::S1 : State::S0);
        auto found=emitted.find(id);
        if (found!=emitted.end()) return found->second;
        auto n=p.nodes[id];
        Sig bit=bits.at(n.var), lo=emit(n.lo), hi=emit(n.hi);
        if (n.lo==0 && n.hi==1) return emitted[id]=bit;
        if (n.lo==1 && n.hi==0) return emitted[id]=m->Not(NEW_ID,bit);
        return emitted[id]=m->Mux(NEW_ID,lo,hi,bit);
    }
    Sig operand(const std::vector<std::pair<Sig,int>> &alts) {
        if (alts.size()==1) return alts[0].first;
        if (alts.size()==2) return m->Mux(NEW_ID,alts[0].first,alts[1].first,emit(alts[1].second));
        std::vector<Sig> values;
        for (auto &alt:alts) values.push_back(w.mask(emit(alt.second),alt.first));
        return w.fold(values,'|');
    }
    void commit() {
        // All predicates and all product operands depend only on primary inputs.
        // Broadcasting a result on don't-care uses therefore cannot create a cycle.
        for (auto &g:groups) if (g.ops.size()>1) {
            Sig a=operand(g.selects[0]), b=operand(g.selects[1]);
            Sig z=m->addWire(NEW_ID,g.width);
            m->addMul(NEW_ID,a,b,z,g.ops[0].sign);
            for (auto &op:g.ops) {
                auto y=op.c->getPort(ID::Y);
                m->remove(op.c);
                m->connect(y,z.extract(0,GetSize(y)));
            }
        }
    }
};

struct AdaptivePass : public Pass {
    AdaptivePass():Pass("mutex_adapt","use demand-driven multiplier binding in a redundant sharing slot") {}
    void help() override {
        log("    mutex_adapt [-demand | -early | -compact | -wide | -hybrid] [selection]\n");
        log("Use after proc and opt_clean, for defined combinational data and valid pmux enables.\n");
        log("Keep the partial route when distinct. Otherwise try mutually exclusive multipliers.\n");
        log("    -hybrid    Use a direct implementation if no partial or demand plan exists.\n");
        log("    -compact   Try sharing plus direct short products.\n");
        log("    -early     Keep short products ahead of selectors.\n");
        log("    -wide      Test the early policy through 32 bits.\n");
        log("    -demand    Try the binder alone, without the partial-route test.\n");
    }
    void execute(std::vector<std::string> args,Design *design) override {
        log_header(design,"Executing MUTEX_ADAPT pass.\n");
        bool force=args.size()>1 && args[1]=="-demand";
        bool wide=args.size()>1 && args[1]=="-wide";
        bool early=wide || (args.size()>1 && args[1]=="-early");
        bool hybrid=args.size()>1 && args[1]=="-hybrid";
        bool compact=hybrid || (args.size()>1 && args[1]=="-compact");
        extra_args(args,(force||early||compact)?2:1,design);
        design->scratchpad_set_bool("mutex.short_products",false);
        design->scratchpad_set_bool("mutex.wide",wide);
        CellTypes types(design);
        for (auto m:design->selected_whole_modules_warn()) {
            if (m->get_blackbox_attribute() || m->has_processes_warn()) continue;
            Options mode;
            Worker w(m,types,mode);
            w.index();w.partition();
            bool distinct=false;
            if (!force) {
                w.plan();
                for (auto &s:w.moved) {
                    auto &e=w.expressions.at(s);
                    if (e.pos.size()>(e.mul()||e.neg.empty()?2u:1u) || e.neg.size()>1)
                        distinct=true;
                }
            }
            bool narrow=false;
            if (!distinct && (early || compact) && GetSize(design->selected_whole_modules_warn())==1)
                for (Cell *c:m->cells()) if (c->type==ID($mul) && GetSize(c->getPort(ID::Y))<=(wide?32:16)) {
                    narrow=true;
                    design->scratchpad_set_bool("mutex.short_products",true);
                    break;
                }
            bool bound=false;
            if (!distinct && !(narrow && early)) {
                DemandBinder binder(w);
                try {
                    binder.propagate();
                    binder.plan();
                    bound=binder.saved>0;
                } catch (ms::BudgetExceeded &) {
                    log("Demand analysis limit reached, keeping original plan.\n");
                }
                if (bound) {
                    binder.commit();
                    log("Demand binding: products=%d saved=%d groups=%d multifanout=%d nodes=%d\n",
                        binder.before,binder.saved,binder.selected,binder.fanout,GetSize(binder.p.nodes));
                }
            }
            if (force) continue;
            if (hybrid && !distinct && !bound) {
                // In the absence of a real partial plan or a demand merge, retain
                // the original mux topology. Reassociate products and lower
                // arithmetic with direct short rows and HA/FA carry chains.
                design->scratchpad_set_bool("mutex.ripple",true);
                design->scratchpad_set_bool("mutex.short_products",true);
                log("Adaptive route: tree\n");
                continue;
            }
            if (bound || narrow) {
                w.moved.clear(); mode.guard_only=true;
            } else {
                w.partial_reduce();
            }
            for (auto &r:w.regions) w.transform(r);
            log("Adaptive route: %s\n",narrow?(bound?"compact_demand":"compact_guard"):bound?"demand":distinct?"partial":"duplicate");
            log("mutex_share %s: regions=%d rewritten=%d moved=%d cross=%d groups=%d late=0 proxy=0\n",
                log_id(m),GetSize(w.regions),w.rewritten,GetSize(w.moved),(bound||narrow)?0:w.multi,w.shared);
        }
    }
} AdaptivePass;
