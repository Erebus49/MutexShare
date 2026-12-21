#pragma once
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <queue>
#include <vector>

namespace ms {
// Maximum-weight closure. Items earn profits and imply opening resources.
// A resource is paid for once, irrespective of the number of items using it.
struct Closure {
    using Weight = std::int64_t;
    struct Arc { int to, rev; Weight cap; };
    using Graph = std::vector<std::vector<Arc>>;
    std::vector<Weight> profits, costs;
    std::vector<std::vector<int>> requirements;
    struct Solution { Weight net; std::vector<bool> take; };

    int resource(Weight c) {
        assert(c > 0);
        costs.push_back(c);
        return int(costs.size())-1;
    }
    void item(Weight p, const std::vector<int>& needs) {
        profits.push_back(p);
        requirements.push_back(needs);
    }
    Solution solve() const {
        const int n = int(profits.size()), s = n + int(costs.size()), t = s+1;
        Graph g(t+1);
        auto edge = [&](int u, int v, Weight c) {
            Arc a{v,int(g[v].size()),c}, b{u,int(g[u].size()),0};
            g[u].push_back(a); g[v].push_back(b);
        };
        Weight total = 0;
        for (auto p : profits) if (p > 0) total += p;
        for (int i=0; i<n; ++i) if (profits[i] > 0) {
            edge(s,i,profits[i]);
            for (int j : requirements[i]) edge(i,n+j,total+1);
        }
        for (int j=0; j<int(costs.size()); ++j) edge(n+j,t,costs[j]);
        std::vector<int> dist(t+1), next(t+1);
        Weight flow = 0;
        for (;;) {
            std::fill(dist.begin(),dist.end(),-1);
            std::queue<int> q;
            dist[s]=0; q.push(s);
            while (!q.empty()) {
                int u=q.front(); q.pop();
                for (auto a : g[u]) if (a.cap && dist[a.to]<0) {
                    dist[a.to]=dist[u]+1;
                    q.push(a.to);
                }
            }
            if (dist[t]<0) break;
            std::fill(next.begin(),next.end(),0);
            auto send = [&](auto&& self, int u, Weight maxflow)->Weight {
                if (u==t) return maxflow;
                for (int& i=next[u]; i<int(g[u].size()); ++i) {
                    auto& a = g[u][i];
                    if (!a.cap || dist[a.to]!=dist[u]+1) continue;
                    auto f=self(self,a.to,std::min(maxflow,a.cap));
                    if (f) {
                        a.cap-=f;
                        g[a.to][a.rev].cap+=f;
                        return f;
                    }
                }
                return 0;
            };
            while (auto f=send(send,s,total)) flow+=f;
        }
        Solution result{total-flow,{}};
        for (int i=0; i<n; ++i) result.take.push_back(dist[i]>=0);
        return result;
    }
};
} // namespace ms
