#include "closure.h"
#include <iostream>
#include <random>
int main() {
    std::mt19937 rng(135519);
    for (int turn=0;turn<1000;++turn) {
        ms::Closure m;
        int n=rng()%10, r=rng()%9;
        for (int i=0;i<r;++i) m.resource(1+rng()%40);
        for (int i=0;i<n;++i) {
            std::vector<int> use;
            for (int j=0;j<r;++j) if (rng()%3==0) use.push_back(j);
            m.item(int(rng()%50)-11,use);
        }
        auto eval=[&](int mask) {
            int used=0;
            std::int64_t result=0;
            for (int i=0;i<n;++i) if ((mask>>i)&1) {
                result+=m.profits[i];
                for (int j : m.requirements[i]) used |= 1<<j;
            }
            for (int j=0;j<r;++j) if ((used>>j)&1) result-=m.costs[j];
            return result;
        };
        std::int64_t exact=0;
        for (int x=0;x<(1<<n);++x) exact=std::max(exact,eval(x));
        auto result=m.solve();
        int x=0;
        for (int i=0;i<n;++i) if (result.take[i]) x|=1<<i;
        if (result.net!=exact || eval(x)!=exact) return 1;
    }
    std::cout<<"PASS: 1000 closure models vs exhaustive enumeration\n";
}
