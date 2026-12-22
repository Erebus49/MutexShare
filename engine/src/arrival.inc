// Arrival-aware route, used only on the combinational RTLIL graph.
// ps values are a cheap scheduling proxy, not the reported STA measurements.
bool arrival_mode=false, area_mode=false;
int held=0, pooled_regions=0, term_matches=0;
std::map<Bit,Cell*> owner;
std::set<Cell*> active, complete;
static int levels(int n) {
    int r=0;
    for (;n>1;n=(n+1)/2) ++r;
    return r;
}
int estimate(const Sig &s,int depth=0) {
    int result=0;
    for (Bit b:s) if (b.wire) {
        auto it=owner.find(b);
        if (it!=owner.end() && !complete.count(it->second)) {
            auto c=it->second;
            if (depth>=256 || !active.insert(c).second) return 1000000;
            auto a=port(c,ID::A), y=port(c,ID::Y);
            int t=estimate(a,depth+1);
            if (c->hasPort(ID::B)) t=std::max(t,estimate(port(c,ID::B),depth+1));
            if (c->type.in(ID($mux),ID($pmux))) {
                auto sel=port(c,ID::S);
                t=std::max(t,estimate(sel,depth+1)+30)+85+50*levels(GetSize(sel));
            } else if (c->type.in(ID($add),ID($sub))) t+=115+65*levels(GetSize(y));
            else if (c->type==ID($mul)) t+=165+105*levels(GetSize(y));
            else t+=40+45*levels(GetSize(a));
            for (Bit out:y) arrivals[out]=t;
            active.erase(c);complete.insert(c);
        }
        auto got=arrivals.find(b);
        result=std::max(result,got==arrivals.end()?200:got->second);
    }
    return result;
}
void initialize_arrival(const std::string &filename) {
    arrival_mode=true;
    area_mode=filename=="-";
    std::map<std::string,int> pins;
    if (!area_mode) {
        std::ifstream file(filename);
        std::string name; int ps;
        if (!file) log_cmd_error("Missing input delays.\n");
        while (file>>name>>ps) pins[name]=ps;
        if (pins.empty() || !file.eof()) log_cmd_error("Invalid input delays.\n");
    }
    for (auto wire:m->wires()) if (wire->port_input) {
        auto s=map(wire);
        std::string name=RTLIL::unescape_id(wire->name);
        for (int j=0;j<GetSize(s);++j) {
            auto pin=name+"["+std::to_string(j)+"]";
            auto p=pins.find(pin);
            if (p==pins.end()) p=pins.find(name);
            if (p==pins.end() && name.substr(0,2)=="in") p=pins.find("in*");
            if (p!=pins.end() && s[j].wire) {arrivals[s[j]]=p->second;++measured;}
        }
    }
    for (auto &x:producer) for (Bit b:x.first) owner[b]=x.second;
    for (auto &r:regions) estimate(port(r.root,ID::Y));
}
// Bound the cost of placing a mask, a balanced combining tree and an arithmetic
// operation after the control. Reject the move for all consumers together.
bool delay_risk(const Sig &s, const Expr &e, const std::map<int,int> &users) {
    if (area_mode) return false;
    int count=GetSize(e.pos)+GetSize(e.neg);
    int delay=e.mul()?165+105*levels(e.width):115+65*levels(e.width);
    delay+=95*std::max(0,levels(count)-1);
    for (auto &u:users) {
        auto &r=regions.at(u.first);
        int ctrl=0;
        for (auto &path:r.leaves.at(s)) {
            int t=0;
            for (auto &b:path) {
                auto sel=port(b.first,ID::S);
                t=std::max(t,ready_at(sel)+(b.second?0:30+55*levels(GetSize(sel))));
            }
            ctrl=std::max(ctrl,t+55*levels(GetSize(path)));
        }
        int after=ctrl+65+55*levels(GetSize(r.leaves))+delay;
        if (after>ready_at(port(r.root,ID::Y))-60) return true;
    }
    return false;
}
// Permute operands only within a single polarity and width. Reuse identical
// terms in one mask slot; the operation and its modular width are unchanged.
void align_terms(Region &r) {
    std::map<Shape,std::vector<Sig>> groups;
    for (const auto &kv:r.leaves) if (moved.count(kv.first))
        groups[expressions.at(kv.first).shape].push_back(kv.first);
    for (auto &g:groups) for (int side=0;side<2;++side) {
        std::vector<std::map<Sig,int>> counts;
        for (auto &leaf:g.second) {
            auto &e=expressions.at(leaf);
            auto &v=side?e.neg:e.pos;
            if (v.size()>counts.size()) counts.resize(v.size());
            for (int i=0;i<GetSize(v);++i) {
                int best=i, worth=0;
                for (int j=i;j<GetSize(v);++j) if (GetSize(v[j])==GetSize(v[i])) {
                    auto it=counts[i].find(v[j]);
                    if (it!=counts[i].end() && it->second>worth) {best=j;worth=it->second;}
                }
                if (best!=i) {std::swap(v[i],v[best]);++term_matches;}
                ++counts[i][v[i]];
            }
        }
    }
}
void dispatch_arrival(bool simple) {
    for (auto &r:regions) {
        const int width=GetSize(port(r.root,ID::Y));
        if (simple) {
            // Timing-sensitive wide adders downstream of selected data are
            // mapped by ABC without fixed library compressor boundaries.
            transform(r); continue;
        }
        if (area_mode && width<=2) continue;
        bool share=false;
        for (auto &kv:r.leaves) if (moved.count(kv.first)) share=true;
        if (share) {align_terms(r);transform(r);++pooled_regions;}
        else schedule(r);
    }
}
