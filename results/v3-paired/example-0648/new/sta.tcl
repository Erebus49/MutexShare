read_liberty cells.lib
read_verilog net.v
link_design tc
read_sdc tc.sdc
report_tns -digits 6
report_worst_slack -digits 6
report_checks -format end -group_count 100000 -digits 6 -no_line_splits
exit
