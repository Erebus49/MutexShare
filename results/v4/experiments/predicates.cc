#include "predicate.h"
#include <cassert>
#include <iostream>
#include <random>
int main() {
    std::mt19937 gen(12631);
    int checks=0;
    for (int round=0;round<200;++round) {
        ms::Predicates p;
        std::vector<unsigned> truth={0,0xffff};
        std::vector<int> expr={0,1};
        for (int v=0;v<4;++v) {
            unsigned word=0;
            for (int x=0;x<16;++x) word|=((x>>v)&1)<<x;
            truth.push_back(word);
            expr.push_back(p.input(v));
        }
        auto eval=[&](int node){
            unsigned bits=0;
            for (int x=0;x<16;++x) {
                int u=node;
                while (u>=2) {
                    auto n=p.nodes.at(u);
                    u=(x>>n.var)&1?n.hi:n.lo;
                }
                bits|=u<<x;
            }
            return bits;
        };
        for (int j=0;j<100;++j) {
            int a=gen()%truth.size(), b=gen()%truth.size(), op=gen()%3;
            unsigned x=truth[a],y=truth[b],want=op==0 ? x&y : op==1 ? x|y : x^y;
            int u=p.apply(op,expr[a],expr[b]);
            assert(eval(u)==want);
            expr.push_back(u);truth.push_back(want);
            int on=p.both(expr[a],expr[b]);
            int off=p.both(expr[a],p.invert(expr[b]));
            int d=p.distinguish(on,off);
            assert((eval(d)&x)==(x&y));
            ++checks;
        }
    }
    std::cout << checks << " predicate and care-set tests passed.\n";
}
