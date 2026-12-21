// q reaches both independent outputs. Optimizing both allows one fewer adder.
module dual(input [4:0] a,b,c,d, input s,t, output [4:0] y,z);
    wire [4:0] p = a+b, q = a+c, r = a+d;
    assign y = s ? p : q;
    assign z = t ? q : r;
endmodule

module external_use(input [4:0] a,b,c,d, input s,t, output [4:0] y,z, output flag);
    wire [4:0] p = a+b, q = a+c, r = a+d;
    assign y = s ? p : q;
    assign z = t ? q : r;
    assign flag = q[2];
endmodule

module kept(input [4:0] a,b,c,d, input s,t, output [4:0] y,z);
    (* keep *) wire [4:0] q = a+c;
    assign y = s ? (a+b) : q;
    assign z = t ? q : (a+d);
endmodule

module sub_tree(input signed [3:0] a,b,c,d,e, input s,t, output signed [6:0] y);
    wire signed [6:0] p = a - (b - c);
    wire signed [6:0] q = d + (a - e);
    wire signed [6:0] r = b - a + d;
    assign y = s ? p : (t ? q : r);
endmodule

module case_default(input [2:0] a,b,c,d, input [5:0] bypass, input [1:0] mode,
                    output reg [5:0] y);
    wire [5:0] p = a*b, q = c*d;
    always @* case (mode)
        2'b00: y = p;
        2'b01: y = q;
        2'b10: y = p;
        default: y = bypass;
    endcase
endmodule

module signed_mul(input signed [2:0] a,b,c,d, input signed [1:0] e,f, input s, output [6:0] y);
    wire signed [6:0] p = a*b*e, q = c*d*f;
    assign y = s ? p : q;
endmodule

module narrow(input [4:0] a,b,c,d, input s, output [5:0] y);
    wire [2:0] t = a+b;
    wire [5:0] p = t+c, q = d+b;
    assign y = s ? p : q;
endmodule

module mixed_groups(input [2:0] a,b,c,d, input [5:0] p, input [1:0] mode, input en, output [5:0] y);
    wire [5:0] x = a*b, z = c*d, r = a+c, s = b+d;
    assign y = en ? (mode[1] ? (mode[0] ? x : r) : (mode[0] ? s : z)) : p;
endmodule

module later_use(input [3:0] a,b,c,d, input s,t, output [3:0] y,z);
    wire [3:0] x = s ? (a+b) : (c+d);
    assign y = t ? (x+c) : (a+d);
    assign z = x;
endmodule
