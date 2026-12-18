# 2026-12-13 真实百炼续跑

基线2ddad50，无子代理。预检20条旧收据、2 unknown、28 current，无并发新调用。

1 DEV-01-bill_of_lading-A extract reused failure=invalid_output reservation=042f0730-7575-45ad-bd0b-51478c7fe14a
2 DEV-01-bill_of_lading-A tools reused failure=None reservation=97bcde8e-5226-4064-9461-aa56b187882c
3 DEV-02-bill_of_lading-A extract reused failure=None reservation=3360ae6a-7135-41a3-aca0-5848d504aa2a
4 DEV-02-bill_of_lading-A tools reused failure=None reservation=fe16c80f-6b27-4b7d-8208-2e91dbba9d73
5 DEV-03-bill_of_lading-A extract reused failure=None reservation=61505536-b231-4f17-8dfb-8898ff714c97
6 DEV-03-bill_of_lading-A tools reused failure=None reservation=51af8447-bf11-49db-ba75-0a59b94d2a5b
7 DEV-04-bill_of_lading-B extract reused failure=None reservation=62d0f9b8-df9d-4f86-9b7f-535fe6d1a2ef
8 DEV-04-bill_of_lading-B tools reused failure=None reservation=96374a31-706c-4ee3-84ae-158a1cca207d
9 DEV-05-bill_of_lading-B extract reused failure=None reservation=a5ce776e-e823-47d6-ace9-88d714eff535
10 DEV-05-bill_of_lading-B tools reused failure=None reservation=14ed20e7-3906-4d6c-8ff4-f6a5589ad501
11 DEV-06-bill_of_lading-B extract reused failure=None reservation=350dfbd8-8597-4009-b194-a73dc3be548b
12 DEV-06-bill_of_lading-B tools reused failure=None reservation=3b020ab3-7a8c-4f8c-9087-d479e2f6bbf2
13 DEV-07-invoice-A extract reused failure=invalid_output reservation=331e21c9-b5bd-448c-9031-c7f50cb1a6c2
14 DEV-07-invoice-A tools reused failure=None reservation=24609017-45dd-4383-b4f8-64162a88810e
15 DEV-08-invoice-A extract reused failure=None reservation=7283eb13-029c-4e47-b099-173d3653369e
16 DEV-08-invoice-A tools reused failure=None reservation=14a836dd-279a-48e4-92ac-9cc8a00108aa
17 DEV-09-invoice-A extract reused failure=None reservation=cbf627b1-8785-4a45-8a6f-a77e28f073f3
18 DEV-09-invoice-A tools reused failure=None reservation=d82e6a0d-ecc9-4c89-81ee-dfe68576bea9
19 DEV-10-invoice-B extract new failure=invalid_output reservation=e34f1003-03af-471c-a470-af142ae98c6b
20 DEV-10-invoice-B tools new failure=None reservation=a70cd46b-c889-4882-b55c-004ba469aa7d
21 DEV-11-invoice-B extract new failure=model_unavailable reservation=16034c61-f53c-4048-a70b-c975a9ceddac
22 DEV-11-invoice-B tools new failure=None reservation=274b90c7-c04b-446e-82e4-b8e567514360
23 DEV-12-invoice-B extract new failure=model_unavailable reservation=e7025d30-b016-4b8a-bbbb-a5eaaa29288b
24 DEV-12-invoice-B tools new failure=None reservation=22649d33-9fd9-4454-8042-1f8b0d60f532
25 DEV-13-packing_list-A extract new failure=invalid_output reservation=27febb52-aabd-4e20-b13d-12ef6e8ee0f3
26 DEV-13-packing_list-A tools new failure=None reservation=a9154bad-cbf5-41d6-bd50-a92941b40bef
27 DEV-14-packing_list-A extract new failure=invalid_output reservation=18a52b96-7d49-46d0-9b76-509efa3dd291
28 DEV-14-packing_list-A tools new failure=model_unavailable reservation=5cea3168-1b35-4071-801a-74f390d1395b
29 DEV-15-packing_list-A extract new failure=invalid_output reservation=dbf06093-741a-41f8-b610-e922975c420c
30 DEV-15-packing_list-A tools new failure=None reservation=02467831-dbb8-448d-ab56-5015ea36fa47
31 DEV-16-packing_list-B extract new failure=invalid_output reservation=f37f7700-b716-47ce-9f56-00599e793ba1
32 DEV-16-packing_list-B tools new failure=model_unavailable reservation=1bb9bd90-dc64-4bdb-a787-0141fa143f48
33 DEV-17-packing_list-B extract new failure=invalid_output reservation=f0885205-1b22-44bc-b23d-5efe811e86c6
34 DEV-17-packing_list-B tools new failure=model_unavailable reservation=81b24396-808f-4be4-8eb3-0fa59cfe656b
35 DEV-18-packing_list-B extract new failure=model_unavailable reservation=2ba587e8-f59a-492d-acdf-95b989324706
36 DEV-18-packing_list-B tools new failure=model_unavailable reservation=bd7d60a4-84e1-477e-a4b1-d2cf83a588d6

第34–36项连续model_unavailable触发停止；37–56未派发。新18/累计38收据，旧18UUID原样，old2unknown保留，三开关实核false。

验证：python -B -m unittest discover -s tests -v，20 passed；git diff --check通过。ignored runner compileall通过。生产安全逻辑未改，报告与离线测试提交追踪。
