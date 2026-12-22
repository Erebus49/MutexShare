// Optional gscl45nm technology mapping after maccmap, before techmap.
// The multi-output library cells must be loaded with read_liberty -lib.
#include "kernel/yosys.h"
#include "kernel/sigtools.h"
#include "kernel/macc.h"
#include "kernel/celltypes.h"
#include <map>
#include <set>
#include <algorithm>
#include <vector>
USING_YOSYS_NAMESPACE
PRIVATE_NAMESPACE_BEGIN
#include "product_tree.inc"
#include "column_heap.inc"
struct PackCompressors : public Pass {
    PackCompressors() : Pass("pack_compressors","use gscl45nm full and half adders for carry-save layers") {}
    void help() override {
        log("    pack_compressors [selection]\n\n");
        log("Replace $fa cells by gscl45nm FAX1 and HAX1. For a binary combinational\n");
        log("module, run after maccmap, opt and read_liberty -lib, before techmap.\n");
    }
    void execute(std::vector<std::string> args, Design *design) override {
        extra_args(args,1,design);
        if (design->scratchpad_get_bool("mutex.soft",false)) {
            design->scratchpad_set_bool("mutex.soft",false);
            log("Wide adders after muxes: allow cross-cell mapping.\n");
            return;
        }
        IdString fa("\\FAX1"),ha("\\HAX1"),sum("\\YS"),carry("\\YC");
        if (!design->module(fa) || !design->module(ha))
            log_cmd_error("Load gscl45nm full and half adder models first.\n");
        int nfa=0,nha=0, wires=0;
        for (auto m:design->selected_whole_modules_warn()) {
            if (m->get_blackbox_attribute()) continue;
            SigMap map(m);
            for (auto cell:m->selected_cells()) {
                if (cell->type!=ID($fa) || cell->has_keep_attr()) continue;
                SigSpec a=map(cell->getPort(ID::A)), b=map(cell->getPort(ID::B)), c=map(cell->getPort(ID::C));
                SigSpec x=cell->getPort(ID::X),y=cell->getPort(ID::Y);
                for (int i=0;i<GetSize(y);++i) {
                    SigBit v[3]; int k=0;
                    for (SigBit bit:{a[i],b[i],c[i]}) if (bit!=State::S0) v[k++]=bit;
                    if (k<2) {
                        m->connect(x[i],State::S0);
                        m->connect(y[i],k?v[0]:SigBit(State::S0));
                        ++wires;
                    } else {
                        auto cc=m->addCell(NEW_ID,k==3?fa:ha);
                        cc->setPort(ID::A,v[0]); cc->setPort(ID::B,v[1]);
                        if (k==3) { cc->setPort(ID::C,v[2]); ++nfa; } else ++nha;
                        cc->setPort(sum,y[i]); cc->setPort(carry,x[i]);
                    }
                }
                m->remove(cell);
            }
        }
        log("Packed compressors: FAX1=%d HAX1=%d passthrough=%d\n",nfa,nha,wires);
    }
} PackCompressors;
PRIVATE_NAMESPACE_END
