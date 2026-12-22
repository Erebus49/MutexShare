// Ordered binary decision diagrams for exact, two-valued demand predicates.
// Nodes 0,1 are false and true. The entire optimisation is skipped on overflow.
#pragma once
#include <algorithm>
#include <map>
#include <tuple>
#include <vector>
#include <climits>
namespace ms {
struct BudgetExceeded {};
struct Predicates {
    struct Node {int var, lo, hi;};
    std::vector<Node> nodes{{INT_MAX,0,0},{INT_MAX,1,1}};
    std::map<std::tuple<int,int,int>,int> uniq, memo;
    std::map<std::pair<int,int>,int> simplified;
    int calls=0;
    void charge() { if (++calls>250000) throw BudgetExceeded{}; }
    int make(int var,int lo,int hi) {
        if (lo==hi) return lo;
        auto x=uniq.emplace(std::make_tuple(var,lo,hi),int(nodes.size()));
        if (x.second) {
            if (nodes.size()>=16384) throw BudgetExceeded{};
            nodes.push_back({var,lo,hi});
        }
        return x.first->second;
    }
    int input(int var) { return make(var,0,1); }
    int branch(int x,int var,bool high) const {
        auto n=nodes[x];
        return n.var!=var ? x : high ? n.hi : n.lo;
    }
    // op 0 AND, 1 OR, 2 XOR.
    int apply(int op,int a,int b,int depth=0) {
        charge();
        if (depth>=160) throw BudgetExceeded{};
        if (a>b) std::swap(a,b);
        if (a==b) return op==2 ? 0 : a;
        if (a==0) return op==0 ? 0 : b;
        if (a==1 && op!=2) return op==0 ? b : 1;
        auto key=std::make_tuple(op,a,b);
        auto it=memo.find(key);
        if (it!=memo.end()) return it->second;
        int v=std::min(nodes[a].var,nodes[b].var);
        int lo=apply(op,branch(a,v,false),branch(b,v,false),depth+1);
        int hi=apply(op,branch(a,v,true),branch(b,v,true),depth+1);
        return memo[key]=make(v,lo,hi);
    }
    int both(int a,int b) {return apply(0,a,b);}
    int either(int a,int b) {return apply(1,a,b);}
    int invert(int a) {return apply(2,a,1);}
    // Find f with f=1 on "on" and f=0 on "off". Everywhere else is free.
    // Eliminate a control when projected on/off assignments remain disjoint.
    int distinguish(int on,int off,int depth=0) {
        charge();
        if (depth>=160) throw BudgetExceeded{};
        if (!on) return 0;
        if (!off) return 1;
        if (on==off) throw BudgetExceeded{};
        auto key=std::make_pair(on,off);
        auto it=simplified.find(key);
        if (it!=simplified.end()) return it->second;
        int v=std::min(nodes[on].var,nodes[off].var);
        int a=branch(on,v,0),b=branch(on,v,1),c=branch(off,v,0),d=branch(off,v,1);
        int r;
        if (!both(a,d) && !both(b,c)) {
            r=distinguish(either(a,b),either(c,d),depth+1);
        } else {
            int lo=distinguish(a,c,depth+1);
            int hi=distinguish(b,d,depth+1);
            r=make(v,lo,hi);
        }
        simplified[key]=r;
        return r;
    }
};
}
