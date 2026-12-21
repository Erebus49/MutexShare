// Part of Worker. Timings are in ps. Probes exist only in an independent
// characterization copy and are never present in the scored circuit.
struct Ready { Sig signal; int ps; };
std::map<Bit,int> arrivals;
int partial_ops=0, measured=0;
void profile() {
    // Stable order determined by traversal from the roots and arm indices.
    // Identity does not depend on process-local cell addresses or SigSpec hashes.
    std::set<Sig> known;
    std::vector<Sig> probes;
    auto add=[&](const Sig &s) {
        if (known.insert(s).second && !s.is_fully_const()) probes.push_back(s);
    };
    auto walk=[&](auto &&self, Cell *c, int depth)->void {
        if (depth>64) return;
        add(port(c,ID::S));
        for (auto &input : arms.at(c)) {
            if (inner(input)) self(self,driver(input),depth+1);
            else add(input);
        }
    };
    for (auto &r : regions) walk(walk,r.root,0);
    std::map<std::string,int> ps;
    if (!opt.profile.empty()) {
        std::ifstream stream(opt.profile);
        if (!stream) log_cmd_error("Cannot open arrival profile %s.\n",opt.profile.c_str());
        std::string name;
        int value;
        while (stream>>name>>value) ps[name]=value;
        if (!stream.eof() || ps.empty()) log_cmd_error("Invalid or empty arrival file.\n");
    }
    for (int i=0;i<GetSize(probes);i++) {
        const Sig &sig=probes[i];
        std::string name="msprobe_"+std::to_string(i);
        if (opt.tap) {
            IdString id=RTLIL::escape_id(name);
            if (m->wire(id)) log_cmd_error("Temporary probe name already in use.\n");
            auto *wire=m->addWire(id,GetSize(sig));
            wire->port_output=true;
            m->connect(Sig(wire),sig);
        } else {
            for (int j=0;j<GetSize(sig);j++) {
                std::string pin=name;
                if (GetSize(sig)>1) pin+="["+std::to_string(j)+"]";
                if (sig[j].wire && ps.count(pin)) {
                    arrivals[sig[j]]=std::max(arrivals[sig[j]],ps.at(pin));
                    ++measured;
                }
            }
        }
    }
    if (opt.tap) m->fixup_ports();
    if (!opt.profile.empty() && !probes.empty() && !measured)
        log_cmd_error("Probe file has no matching pins for this module.\n");
    log("Timing profile: %d probe buses, %d measured bits.\n",GetSize(probes),measured);
}
int ready_at(const Sig &s) const {
    int ps=0;
    for (Bit b : s) if (b.wire) {
        auto it=arrivals.find(b);
        ps=std::max(ps,it==arrivals.end()?200:it->second);
    }
    return ps;
}
Ready earliest(std::vector<Ready> v, char op, int delay) {
    // Earliest-ready pair first for an equal-delay, commutative binary tree.
    // The insertion key is a deterministic tie break, not a pointer address.
    using Key=std::pair<int,int>;
    std::map<Key,Sig> q;
    int id=0;
    for (auto &a:v) q.emplace(Key(a.ps,id++),a.signal);
    log_assert(!q.empty());
    while (q.size()>1) {
        auto a=*q.begin(); q.erase(q.begin());
        auto b=*q.begin(); q.erase(q.begin());
        Sig s=op=='&' ? m->And(NEW_ID,a.second,b.second) : m->Or(NEW_ID,a.second,b.second);
        q.emplace(Key(b.first.first+delay,id++),s);
    }
    return {q.begin()->second,q.begin()->first.first};
}
Ready timed_guard(const std::vector<Path> &paths) {
    std::vector<Ready> all;
    for (auto &path:paths) {
        std::vector<Ready> one;
        for (auto &branch:path) {
            Sig s=port(branch.first,ID::S);
            int t=0;
            if (branch.second) t=ready_at(s.extract(branch.second-1,1));
            else {
                t=ready_at(s)+30;
                for (int n=GetSize(s);n>1;n=(n+1)/2) t+=55;
            }
            auto found=conditions.find(branch);
            if (found==conditions.end()) {
                Sig pred=branch.second?s.extract(branch.second-1,1):
                    m->Not(NEW_ID,GetSize(s)==1?s:m->ReduceOr(NEW_ID,s));
                found=conditions.emplace(branch,pred).first;
            }
            one.push_back({found->second,t});
        }
        all.push_back(earliest(one,'&',55));
    }
    return earliest(all,'|',55);
}
void schedule(Region &r) {
    if (r.paths<=2) return;
    int w=GetSize(port(r.root,ID::Y));
    std::vector<std::pair<Sig,Ready>> data;
    for (auto &it:r.leaves) data.push_back({it.first,timed_guard(it.second)});
    Sig result;
    for (int offset=0;offset<w;offset+=4) {
        int n=std::min(4,w-offset);
        std::vector<Ready> bits;
        for (auto &entry:data) {
            Sig part=entry.first.extract(offset,n);
            int arrival=std::max(entry.second.ps+55,ready_at(part))+60;
            bits.push_back({mask(entry.second.signal,part),arrival});
        }
        result.append(earliest(bits,'|',65).signal);
    }
    Sig y=r.root->getPort(ID::Y);
    m->remove(r.root); m->connect(y,result);
    ++rewritten;
}
// Compute a bounded set of sums/products before the selector and leave
// the final combination after it. Never cross an intermediate truncation.
void partial_reduce() {
    for (const auto &s:moved) {
        Expr &e=expressions.at(s);
        auto reduce=[&](std::vector<Sig> &terms,int target) {
            const int n=GetSize(terms);
            if (n<=target) return;
            std::vector<Sig> chunks;
            for (int i=0;i<target;i++) {
                std::vector<Sig> v(terms.begin()+n*i/target,terms.begin()+n*(i+1)/target);
                chunks.push_back(fold(v,e.mul()?'*':'+',e.width,e.sign()));
            }
            partial_ops+=n-target;
            terms=std::move(chunks);
        };
        if (e.mul()) {
            reduce(e.pos,2);
            e.shape.resize(1);
            for (auto &v:e.pos) e.shape.push_back(GetSize(v));
        } else {
            // Preserve at least one post-selection arithmetic operation.
            reduce(e.pos,e.neg.empty()?2:1);
            reduce(e.neg,1);
        }
    }
}
