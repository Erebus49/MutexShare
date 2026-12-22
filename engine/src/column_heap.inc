// Sum-of-products lowering. The exact value of each column is interpreted
// modulo 2^width. Negated bits use -b == (1-b) - 1, including the sign column.
struct ColumnHeap {
    Module *m;
    int width;
    using Column = std::vector<SigBit>;
    std::vector<Column> columns;
    std::vector<int> correction;
    ColumnHeap(Module *module,int w): m(module),width(w),columns(w),correction(w+1,0) {}
    void put(SigBit b,int col,bool negate=false) {
        if (col>=width || b==State::S0) return;
        if (b==State::S1) { correction[col]+=negate?-1:1; return; }
        if (negate) {
            b=m->Not(NEW_ID,b).as_bit();
            --correction[col];
        }
        columns[col].push_back(b);
    }
    void addend(const Macc::port_t &p) {
        for (int i=0;i<std::min(width,GetSize(p.in_a));++i)
            put(p.in_a[i],i,p.do_subtract ^ (p.is_signed && i==GetSize(p.in_a)-1));
    }
    // Modified Booth, radix four. For multiplier bits (hi,mid,lo), the digit
    // is lo+mid-2*hi. One extra high digit is needed for an even-width unsigned B.
    void product(const Macc::port_t &p) {
        SigSpec a=p.in_a,b=p.in_b;
        if (GetSize(a)<GetSize(b)) std::swap(a,b);
        int n=GetSize(a), k=GetSize(b);
        if (!n || !k) return;
        auto bit=[&](int i)->SigBit{
            if (i<0) return State::S0;
            if (i<k) return b[i];
            return p.is_signed ? b[k-1] : SigBit(State::S0);
        };
        for (int j=0;j<std::min(width,k+int(!p.is_signed));j+=2) {
            SigBit hi=bit(j+1),mid=bit(j),lo=bit(j-1);
            SigBit single=m->Xor(NEW_ID,mid,lo).as_bit();
            SigBit diff=m->Xor(NEW_ID,hi,mid).as_bit();
            SigBit twice=m->And(NEW_ID,m->Not(NEW_ID,single),diff).as_bit();
            SigBit neg=p.do_subtract ? m->Not(NEW_ID,hi).as_bit() : hi;
            // Store the sign bit with a negative coefficient, avoiding long
            // sign-extension runs. Inverting the row plus a low carry negates it.
            int bits=std::min(width-j,n+1+int(!p.is_signed));
            SigSpec ax=a;
            ax.extend_u0(bits,p.is_signed);
            SigSpec ax2(State::S0);
            if (bits>1) ax2.append(ax.extract(0,bits-1));
            auto z1=m->And(NEW_ID,ax,SigSpec(single,bits));
            auto z2=m->And(NEW_ID,ax2,SigSpec(twice,bits));
            auto pp=m->Xor(NEW_ID,m->Or(NEW_ID,z1,z2),SigSpec(neg,bits));
            for (int i=0;i<bits;++i) put(pp[i],j+i,i+1==bits && j+bits<width);
            put(neg,j);
        }
    }
    void layer(int limit) {
        // Dadda height schedule. A carry generated in a layer can only enter
        // the next layer. Never form an unintended horizontal ripple here.
        std::vector<Column> next(width);
        SigSpec a,b,c;
        std::vector<int> dest;
        for (int i=0;i<width;++i) {
            auto &col=columns[i];
            int excess=std::max(0,GetSize(col)+GetSize(next[i])-limit);
            int used=0;
            for (int k=0;k<excess;k+=2) {
                const bool full=k+1<excess;
                log_assert(used+2+int(full)<=GetSize(col));
                a.append(col[used++]);
                b.append(col[used++]);
                c.append(full ? col[used++] : SigBit(State::S0));
                // Reserve slots before processing the column to the left.
                next[i].push_back(State::Sx);
                if (i+1<width) next[i+1].push_back(State::Sx);
                dest.push_back(i);
            }
            next[i].insert(next[i].end(),col.begin()+used,col.end());
            log_assert(GetSize(next[i])<=limit);
        }
        if (!dest.empty()) {
            SigSpec x=m->addWire(NEW_ID,GetSize(dest)), y=m->addWire(NEW_ID,GetSize(dest));
            m->addFa(NEW_ID,a,b,c,x,y);
            std::vector<int> first(width,0);
            for (int j=0;j<GetSize(dest);++j) {
                int i=dest[j];
                next[i][first[i]++]=y[j];
                if (i+1<width) next[i+1][first[i+1]++]=x[j];
            }
        }
        columns.swap(next);
    }
    void finish(const SigSpec &out,bool ripple) {
        int height=0;
        for (int i=0;i<width;++i) {
            int rem=correction[i]&1;
            correction[i+1]+=(correction[i]-rem)/2;
            if (rem) columns[i].push_back(State::S1);
            height=std::max(height,GetSize(columns[i]));
        }
        std::vector<int> targets;
        for (int x=2;x<height;x+=x/2) targets.push_back(x);
        while (!targets.empty()) { layer(targets.back()); targets.pop_back(); }
        SigSpec u,v;
        for (auto &col:columns) {
            u.append(col.empty()?SigBit(State::S0):col[0]);
            v.append(col.size()<2?SigBit(State::S0):col[1]);
        }
        if (ripple && width<=8) {
            // Short final adders use a carry chain of real FA/HA cells.
            SigBit cin=State::S0;
            for (int i=0;i<width;++i) {
                if (cin==State::S0 && v[i]==State::S0) {
                    m->connect(out[i],u[i]); continue;
                }
                SigSpec cout=m->addWire(NEW_ID,1);
                m->addFa(NEW_ID,u[i],v[i],cin,cout,out[i]);
                cin=cout.as_bit();
            }
        } else m->addAdd(NEW_ID,u,v,out);
    }
    // Short products: form only the bit pairs that can reach the output.
    // Interpret each signed top bit as having a negative coefficient.
    // put() supplies the modular two's-complement correction for each negative bit.
    void short_product(const Macc::port_t &p) {
        const int na=GetSize(p.in_a), nb=GetSize(p.in_b);
        for (int j=0;j<nb && j<width;++j) {
            int count=std::min(na,width-j);
            auto pp=m->And(NEW_ID,p.in_a.extract(0,count),SigSpec(p.in_b[j],count));
            for (int i=0;i<count;++i) {
                bool negative=p.do_subtract ^ (p.is_signed && i==na-1) ^ (p.is_signed && j==nb-1);
                put(pp[i],i+j,negative);
            }
        }
    }

};

struct ColumnProducts : public Pass {
    ColumnProducts():Pass("column_products","fuse products into a radix-four Dadda compressor tree") {}
    void help() override {
        log("    column_products [selection]\n\n");
        log("Lower binary combinational $macc and $macc_v2 cells before maccmap.\n");
    }
    void execute(std::vector<std::string> args,Design *design) override {
        extra_args(args,1,design);
        int done=0, compacted=0;
        bool compact=design->scratchpad_get_bool("mutex.short_products",false);
        int limit=design->scratchpad_get_bool("mutex.wide",false) ? 32 : 16;
        design->scratchpad_set_bool("mutex.short_products",false);
        design->scratchpad_set_bool("mutex.wide",false);
        for (auto m:design->selected_whole_modules_warn()) {
            if (m->get_blackbox_attribute() || m->has_processes_warn()) continue;
            for (auto cell:m->selected_cells()) {
                if (!cell->type.in(ID($macc),ID($macc_v2)) || cell->has_keep_attr()) continue;
                auto y=cell->getPort(ID::Y);
                int w=GetSize(y);
                if (w<2 || w>256) continue;
                Macc mac;
                mac.from_cell(cell);
                bool mul=false,ok=GetSize(mac.ports)<=128;
                for (auto &p:mac.ports) {
                    mul |= !p.in_b.empty();
                    if (GetSize(p.in_a)>256 || GetSize(p.in_b)>256) ok=false;
                    for (const auto &s:{p.in_a,p.in_b})
                        for (auto b:s) if (!b.wire && b!=State::S0 && b!=State::S1) ok=false;
                }
                if (!ok || !mul) continue;
                ColumnHeap heap(m,w);
                for (auto &p:mac.ports)
                    if (p.in_b.empty()) heap.addend(p);
                    else if (compact && w<=limit && std::min(GetSize(p.in_a),GetSize(p.in_b))<=limit/2) {
                        heap.short_product(p);++compacted;
                    } else heap.product(p);
                heap.finish(y,design->scratchpad_get_bool("mutex.ripple",false));
                m->remove(cell);
                ++done;
            }
        }
        design->scratchpad_set_bool("mutex.ripple",false);
        if (compact) log("Direct short products: %d.\n",compacted);
        log("Column-based multiply-accumulates: %d.\n",done);
    }
} ColumnProducts;
