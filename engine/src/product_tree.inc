// Reassociate same-width products over Z/(2^W), leaving truncations and
// externally used intermediates as leaves. Signed factors retain their sign.
struct BalanceProducts : public Pass {
    BalanceProducts() : Pass("balance_products","balance private equal-width multiplier trees") {}
    void help() override {
        log("    balance_products [selection]\n\n");
        log("Rebuild single-use multiplier chains after proc and opt_clean.\n");
    }
    void execute(std::vector<std::string> args,Design *design) override {
        extra_args(args,1,design);
        CellTypes ct(design);
        int changed=0;
        for (auto m:design->selected_whole_modules_warn()) {
            if (m->get_blackbox_attribute() || m->has_processes_warn()) continue;
            SigMap alias(m);
            std::map<SigBit,int> uses;
            std::map<SigSpec,Cell*> drivers;
            std::set<SigBit> blocked;
            std::set<Cell*> nested;
            for (auto w:m->wires()) if (w->port_output || w->get_bool_attribute(ID::keep))
                for (auto b:alias(w)) blocked.insert(b);
            for (auto cell:m->cells()) {
                for (auto &kv:cell->connections()) {
                    if (!ct.cell_output(cell->type,kv.first) || ct.cell_input(cell->type,kv.first))
                        for (auto b:alias(kv.second)) ++uses[b];
                }
                if (cell->type!=ID($mul) || cell->has_keep_attr()) continue;
                if (cell->getParam(ID::A_SIGNED)!=cell->getParam(ID::B_SIGNED)) continue;
                auto y=alias(cell->getPort(ID::Y));
                if (!y.empty() && GetSize(y)<=4096) drivers[y]=cell;
            }
            auto child=[&](Cell *parent,const SigSpec &s)->Cell*{
                auto it=drivers.find(s);
                if (it==drivers.end() || GetSize(s)!=GetSize(parent->getPort(ID::Y))) return nullptr;
                if (parent->getParam(ID::A_SIGNED)!=it->second->getParam(ID::A_SIGNED)) return nullptr;
                for (auto b:s) if (!b.wire || uses[b]!=1 || blocked.count(b)) return nullptr;
                return it->second;
            };
            for (auto &kv:drivers)
                for (auto id:{ID::A,ID::B}) if (Cell *sub=child(kv.second,alias(kv.second->getPort(id)))) nested.insert(sub);
            for (auto &kv:drivers) {
                Cell *cell=kv.second;
                if (nested.count(cell)) continue;
                std::vector<SigSpec> leaves;
                auto scan=[&](auto &&self, Cell *c,int depth)->bool{
                    if (depth>=32 || leaves.size()>64) return false;
                    for (auto id:{ID::A,ID::B}) {
                        auto s=alias(c->getPort(id));
                        if (Cell *sub=child(c,s)) {
                            if (!self(self,sub,depth+1)) return false;
                        } else leaves.push_back(s);
                    }
                    return true;
                };
                if (!scan(scan,cell,0) || leaves.size()<4 || leaves.size()>64) continue;
                auto y=cell->getPort(ID::Y);
                int w=GetSize(y);
                bool sign=cell->getParam(ID::A_SIGNED).as_bool();
                while (leaves.size()>1) {
                    std::vector<SigSpec> next;
                    for (int i=0;i+1<GetSize(leaves);i+=2) {
                        SigSpec z=m->addWire(NEW_ID,w);
                        m->addMul(NEW_ID,leaves[i],leaves[i+1],z,sign);
                        next.push_back(z);
                    }
                    if (leaves.size()%2) next.push_back(leaves.back());
                    leaves.swap(next);
                }
                // Defer removing old cells until all root traversals are done.
                m->connect(y,leaves.front());
                cell->setPort(ID::Y,m->addWire(NEW_ID,w));
                ++changed;
            }
        }
        log("Balanced %d product trees.\n",changed);
    }
} BalanceProducts;
