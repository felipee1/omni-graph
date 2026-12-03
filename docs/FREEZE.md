# Frozen set (self-freeze at the end of M1, PLAN 14.2)

SHA-256 of goals.toml and every file under bench/keys/, bench/sets/, fixtures/acme/ and arena/tasks/*/hidden/. Written by the unattended run; to be reviewed by a human. Checked by scripts/check_frozen.py.

Refreshed 2026-12-01 after a human decision (FINDINGS item 3 and 5): goals.toml drops the N3 gate and defers L1.recall and L1.ece until the linking test set has at least 100 pairs. No other frozen file changed.

Refreshed 2026-12-01 after a second human decision (FINDINGS items 4, 6 and 7): goals.toml sets the Q1 margin over N2 to 0.05, Q2 to Recall@20 >= 0.85, the Q8.reranker margin to 0.0, and records UC06 under settings.known_limitations. No other frozen file changed.

Refreshed 2026-12-01 after a third human decision (FINDINGS item 11): goals.toml adds UC24 to settings.known_limitations. No other frozen file changed.

Refreshed 2026-12-01 after a fourth human decision (FINDINGS items 4 and 11): goals.toml locks Q6.coverage >= 0.72 and Q6.precision >= 0.45 (train-fitted F2 cut, all test queries), and bench/keys/usecases.json accepts ADJUDICATE for UC22. No other frozen file changed.

Refreshed 2026-12-02 after a fifth human decision (pre-registration fix before freezing, after the exploratory overnight arena): arena/tasks/A1/hidden/test_a1.py now matches Acme's additive-change rule (the event keeps `total` and adds `total_cents`; billing reads `total_cents`), where it previously required the in-place rename the rule forbids. Outside the frozen set in the same decision: A1's prompt, every task's workspace.toml (C0, C2 and C3 all open the five repositories; C1 removed) and arena/PREREGISTRATION.md (H2 and H8 against C0 and C2). No other frozen file changed.

Refreshed 2026-12-02 after a sixth human decision: arena/tasks/A3/hidden/test_a3.py now matches Acme's additive-change rule (the HTTP order response keeps `total` and adds `total_cents`; the storefront reads `total_cents`), as A1 does; A3's prompt changed to match. No other frozen file changed.

Refreshed 2026-12-02 after a seventh human decision (FINDINGS item 16, v1.1 tool surface): bench/keys/usecases.json UC02 lists 12 tools, adding `omni_write_skill` to the 11 (which already included `omni_ingest_external`, now implemented). This deviates from PLAN UC02's "exactly 11 tools". No other frozen file changed.

`261d85a706bc2ff741810b152af74a37817e1560a03782304c5fff48b4c25667`  `arena/tasks/A1/hidden/test_a1.py`
`9dc5628ec54ea0d76316f806a1c51d9d2470acdb0fbe74e283969e36a658d651`  `arena/tasks/A2/hidden/test_a2.py`
`8f5b38303c99cbe87bb6ce89aa446daf1bc0775fcf7b020daf6b1a4f4d966979`  `arena/tasks/A3/hidden/test_a3.py`
`4b82ff5fcaa5345e64e557ec1754f33a63d38209d66b7f6d9db4f28962d5d380`  `arena/tasks/A4/hidden/test_a4.py`
`8c855f3bd4ddbebe4971011f63ad588a692b0232fd0c408db9d7e186226e9e03`  `arena/tasks/A5/hidden/test_a5.py`
`3bb204669bab4d086facc35cf28f98ce183ae8ff9612920351871a9f056a4c9b`  `arena/tasks/A6/hidden/test_a6.py`
`08fe30b06435d6e1d94ba4826b51354a9e587c4626eec6d7747f7521de6a276b`  `arena/tasks/B1/hidden/check_rules.py`
`d537aa9712dfca1dcf5b3bcc73ddd3076932cc14cf8b7ca6e45bf8e67c5e8baf`  `arena/tasks/B1/hidden/test_b1.py`
`08fe30b06435d6e1d94ba4826b51354a9e587c4626eec6d7747f7521de6a276b`  `arena/tasks/B2/hidden/check_rules.py`
`9d06a5c98d9be2cc74e236357065fa46d24709e320830a7a2b51cab5d327d9a1`  `arena/tasks/B2/hidden/test_b2.py`
`08fe30b06435d6e1d94ba4826b51354a9e587c4626eec6d7747f7521de6a276b`  `arena/tasks/B3/hidden/check_rules.py`
`aadb98f1af588347a8d8ce311053ae90bf0ca1d9a8233aedfc86c59b010dd271`  `arena/tasks/B3/hidden/test_b3.py`
`08fe30b06435d6e1d94ba4826b51354a9e587c4626eec6d7747f7521de6a276b`  `arena/tasks/B4/hidden/check_rules.py`
`49399efc2cca5ca7079e2cc4d5d2917b918b39c822dcf033aad89e1f30984733`  `arena/tasks/B4/hidden/test_b4.py`
`08fe30b06435d6e1d94ba4826b51354a9e587c4626eec6d7747f7521de6a276b`  `arena/tasks/B5/hidden/check_rules.py`
`3cd5a0739256e063233f19acd8f44d4873cdab71e06a9a07187f42669fb4511a`  `arena/tasks/B5/hidden/test_b5.py`
`14397ba4dc4aba2c57e96c87bffafe300df21b09112c8ce266929c4e73f35df0`  `arena/tasks/C1/hidden/test_c1.py`
`92e86fd01852db9ee9d4c5f3d40efde02d0f2120b38ce157fd0a9cf8e0671970`  `arena/tasks/C2/hidden/test_c2.py`
`099527bbd2cbfaaf9087379ec5b5d277628f7d4780faa503aab6b4266e2e0779`  `arena/tasks/C3/hidden/test_c3.py`
`f398fa0ac4d11535eb05d3ba833e147249dfb187341ffd3a37f26ff6c88e2026`  `arena/tasks/C4/hidden/test_c4.py`
`0c9058a846b5c56387a777737d8f19d9c3dbb70f82bad71f96d529b435b609cd`  `arena/tasks/E1/hidden/test_e1.py`
`97a56e50b1aa42a21df61dd24fe90fd804fb3ca707bc5442dc054283e72fa74a`  `arena/tasks/E2/hidden/test_e2.py`
`d7213b5b4b1ad047946493fb2c41e411b4c217aded327c7e5cf3040dd9f99554`  `arena/tasks/E3/hidden/test_e3.py`
`5a681c77d3c9ac09955e995d845a6ddc2d2217cb04b191c35b1ddd008a00dc9b`  `bench/keys/impact.json`
`2037c30432c89de11e6f77088d90b98635fda7e04c9980e0c0263b64507318fd`  `bench/keys/retrieval.jsonl`
`882b196010613401450f5e48a9eac7365221161ec5947956435484f75aa6515f`  `bench/keys/usecases.json`
`9203d04d659f2cad036de1fc89a7ea75033474ab832414b48a6605cbfb5434e1`  `bench/sets/clusters.json`
`3d7b22b067be099b6c98061ccbf6c86662cca294c8e1fccc55459a66e0bf704f`  `bench/sets/compaction.jsonl`
`99d68b01dbf8550c24a1831451553cba0ba208be75b8fcadde8ca1cc855af095`  `bench/sets/contracts.jsonl`
`6c1b3d93bcb39d5a5ade6956a9684e5171a423190d8f422de59e1868d3e26419`  `bench/sets/learned-acme.json`
`4988425de55882d04e157b9c499e7cacfc5993314c8358ad2db411e27db23d61`  `bench/sets/learned-team.json`
`ebfb8d4ba133b160e120ad9518180705b44d07d1ea151bee09aa6b8fb13f3eb5`  `bench/sets/linking.jsonl`
`817e3f0844b8e1c1724a708baa6991b2eee4c46db6d3584d46295bdffa65e17a`  `bench/sets/paraphrase.jsonl`
`0762c1b313b696f4ab84804ddd039ab05e8fa5838c4ba628fb8af9d9c67d9c5d`  `bench/sets/staleness.jsonl`
`82a4fe046a1e108b5d6bd7c80900ef2dbc448d6448061149c4fc712af9872d4a`  `fixtures/acme/acme-common/acme_common/__init__.py`
`4b512cdbe384e14bd5df7a2cfa152b343aea5341d89d49adf391f22ddb098401`  `fixtures/acme/acme-common/acme_common/ids.py`
`244ebd8328932b269591fb4cd4639a4c9b4ddb945e52de6ac235eea0d7a47ab2`  `fixtures/acme/acme-common/acme_common/money.py`
`36f0811ddde9060b42d4f293998c3dcf0a796f2d1bf6d7c04aaabdd9a7c508a8`  `fixtures/acme/acme-common/pyproject.toml`
`3f387faa5f362342ad1b3c64ba76863459ff292ee6c4877a2618f4fc86a26a9b`  `fixtures/acme/acme-common/README.md`
`4683f44b6eb9dbc98c4ca5dd021be3946b76ab68de21e1504b76424e97637839`  `fixtures/acme/acme-common/tests/test_money.py`
`636d5ec44d5e99302ad03f99cd0f9109c7c2209b521b5477f29813f4036f6b70`  `fixtures/acme/analytics/.env.example`
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`  `fixtures/acme/analytics/analytics/__init__.py`
`66d5a168827d7709a6280db98aeb2e930c63bb7dcd65cce332e9e922442d082e`  `fixtures/acme/analytics/analytics/consumers.py`
`13bdfc5a31891dfa4253f1c9a38d08964a7cf4d8b0ae0c4b0af854e3719fed86`  `fixtures/acme/analytics/analytics/reports.py`
`e2aceffcafc36b69eae4b732ef76a4555374350017bae28ee242ddf91f00c7af`  `fixtures/acme/analytics/pyproject.toml`
`5a7970267f640d6767d2cb7fc073447629d678d1fe994f2309b8f07e2946be2c`  `fixtures/acme/analytics/README.md`
`a7428a3f87562e17e10bf4415b445e69649ad1182a49d11f603d23a6adba53e3`  `fixtures/acme/billing-worker/.env.example`
`bed133865bed23c4e5cc116b0cd4001d825b6b6d5068adbcee180babbcdc0105`  `fixtures/acme/billing-worker/.omni/rules/money.md`
`e09b512e2d041881f2d38c80eca55a30ded97a8785e9cbb8cff3e8503ef0b8fa`  `fixtures/acme/billing-worker/config/app.yml`
`7814ff543d4d08d4e445286c1ed8625d5da8ea0847a708602db41555fb51ebe2`  `fixtures/acme/billing-worker/docs/runbook.md`
`a507d2ed53a5e74450cb041793799f6c269cade8d68fbb1da11808375a9b1f88`  `fixtures/acme/billing-worker/pyproject.toml`
`441adddbe317fe5be0d02eed1b65e31fb1d58e80d86aa84f9c81c829d1af4eea`  `fixtures/acme/billing-worker/README.md`
`588c7ac43dd4c471f1c7b55447856ddde9dd60ac76ca77d478e9eb7cec90cecc`  `fixtures/acme/billing-worker/tests/test_handlers.py`
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`  `fixtures/acme/billing-worker/worker/__init__.py`
`9cd7ebf3ca909ff78060a118372ab041d64c32c410bb7459f48cb26f036b073c`  `fixtures/acme/billing-worker/worker/config.py`
`d115a2cc2624965ffd48c4aede702732f83d78c2eba611e03179d5189315e8ff`  `fixtures/acme/billing-worker/worker/consumer.py`
`c013900759d2fc005b9274036d6700656a24c8eca1f5af36db56b6faf666b33c`  `fixtures/acme/billing-worker/worker/handlers.py`
`620a603b3a73a4c9dfc47d97e2c12f5996caab6a9fcb52ca0b4771b8e0921e2d`  `fixtures/acme/billing-worker/worker/invoices.py`
`41b978f1813e739f8f91c4f0b2e930d5e47447b8142536da6659978ea74fcae4`  `fixtures/acme/billing-worker/worker/orders_client.py`
`003d62af5a92feaef5033f42609747e26cdf484bf8eb9e9d812c29ed852e88f9`  `fixtures/acme/global/modes/reviewer.md`
`4da386374145944b6a70bb2cab3a90eb3bac7df68ac2781d6cd4a0cc7718fc38`  `fixtures/acme/global/rules/breaking-changes.md`
`c4a0f5d578c4a5c6518afc84bd4cef8968d62ec7f70d36c70e651d526937238d`  `fixtures/acme/global/rules/secrets.md`
`41319d177239908105dbfe9fceece7a581708d50e03e1c9ad494fa5575e87e12`  `fixtures/acme/global/skills/add-fastapi-endpoint.md`
`d1f7b7aee7218d6c5636fbbd593a225e8ecad7232cb2b23a5765d8a4f7ed823c`  `fixtures/acme/global/skills/add-kafka-consumer.md`
`c6bd03dd15afde211d9ebe5fbd6aba54b48918c953132246241ab7b83e867953`  `fixtures/acme/global/skills/api-route-checklist.md`
`fed6b5bff3089ae4532fd745dedd0545ae685c4fa7d5ed65b03b4ede861d0d55`  `fixtures/acme/global/skills/http-handler-howto.md`
`4f889be61a83b8ca3b66e9edd9d9461d64a0445d3723418e5cf7841559c9df0f`  `fixtures/acme/global/skills/new-rest-endpoint.md`
`c8ac0e6dab4338337ba74fab2290a5901573500601beac56ae9256872e665a4b`  `fixtures/acme/global/skills/openapi-first-endpoint.md`
`837244929c7eebd980dfc1d8aab89acde02c785f2e21e85ddc344f631028854a`  `fixtures/acme/global/skills/release-service.md`
`9fec1352385b40bea4609931c73403435207b40e64e7ec860cb933f67c0cceac`  `fixtures/acme/orders-api/.env.example`
`e99a8dfef5751dc0653002e4c62dd3fa4f8188f671d6334d2c9964f0266ae258`  `fixtures/acme/orders-api/.omni/rules/money.md`
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`  `fixtures/acme/orders-api/app/__init__.py`
`05a273c1e2516082099d19dff793dee5731a95c854d088f8224f0831ed55d336`  `fixtures/acme/orders-api/app/archive.py`
`12b01baee31d73e9ee0e87bc13568b769b7003254fc471782ce74bec7defeddc`  `fixtures/acme/orders-api/app/events.py`
`6defad6935678a3b21fb6076a21bba1f4f84d8b44f2c3417116a400b512a4e9b`  `fixtures/acme/orders-api/app/invoices_listener.py`
`6f14ffbe83fae735808d46bd51efcd28a470bb60a6ce29f3698cb1d1bcf5a5e8`  `fixtures/acme/orders-api/app/main.py`
`5adc035bfd825980c2e62214c500944442f2e8480bf243b86baa9eee9c0d2166`  `fixtures/acme/orders-api/app/models.py`
`0f725821f273ca7f9f1b06c92c7e2dca0875fafa5d80e2a6e678629b26b40248`  `fixtures/acme/orders-api/app/orders.py`
`1b9bf65bd71d3e1c31886f50aef9a3c79c1fabd363f15e80bc9d2d5ecb4239d2`  `fixtures/acme/orders-api/app/repository.py`
`b87c78cb9e7b5b418e54903d4c5abc686bd835df60fad14fb6efefd6c3e05703`  `fixtures/acme/orders-api/app/routes.py`
`2ed605c9caef228e63353598edc5c4b94ebf2b47df526d9660a46ef0c5c35f0e`  `fixtures/acme/orders-api/app/settings.py`
`989fa14077e65795c1edd88b89e8f96cd03c6fc68be84d902d7b4945179804b8`  `fixtures/acme/orders-api/docs/architecture.md`
`0f617c2e1b59dc3125dc0a8468cc6ddea32fef99838b076f4adb2038b970257d`  `fixtures/acme/orders-api/docs/legacy-notes.md`
`7aa2b83280f268a39ead3612a8dd14f39678445522b1d8e47ee821b2a06c6c50`  `fixtures/acme/orders-api/openapi.json`
`f018a4af65189696a6496fb1468510312f41cd84b5b60157057572ff2276593c`  `fixtures/acme/orders-api/pyproject.toml`
`f045e00397f1ed51754db40774916f6e7f199a19b00b2a6e924358ffa453a8f0`  `fixtures/acme/orders-api/README.md`
`1fd80d52cba4c800f7d789358f475ebeda186ef7c584f155d9140aada020e8bb`  `fixtures/acme/orders-api/tests/test_orders.py`
`aa712a2855ed6a6da9e40a86c97aca8cbbee28412e2cb75ecfe56796d8375114`  `fixtures/acme/storefront/.env.example`
`ebc04f7853673f7e131b5866fcb823734bc92b57f67d1e24e0cc94fdae971c32`  `fixtures/acme/storefront/package.json`
`0e33d2147842e6a270b729881b34fc6bf4309cb4643df45f1fa7d9be0f153cc0`  `fixtures/acme/storefront/README.md`
`59dded8624d40b114ca71de3a6285b62781e299af31902b5c1067ddeb5e12f97`  `fixtures/acme/storefront/src/api/cmsClient.ts`
`f513f64e5a7b8b8c287f364fad72bb11086d91dd7fa154569b182d223d325741`  `fixtures/acme/storefront/src/api/ordersClient.ts`
`9b2de6b86d24c009d0e152b20073405876729e34e52b810e2967b99bd3a68fdb`  `fixtures/acme/storefront/src/checkout.ts`
`df07232e1e15a1d0d0eaaa1f5b4502c0377d894c9f801fd65653bf2d9b7687d6`  `fixtures/acme/storefront/src/config.ts`
`26e86cd4248b88d2e7237ad99a08cdeddb33e1ec7042d7bef3214e93ec0ba93b`  `fixtures/acme/storefront/src/money.ts`
`7ffd0c5e2bff15fa8d85a2fe6385e24910952c10d7eb1fb0ff0451386542bcfa`  `fixtures/acme/storefront/src/orders.ts`
`af6db2fa4feffc2633df5f7704853d6f5d3558cfac1bd3719d452ed15c8fe115`  `fixtures/acme/storefront/src/types.ts`
`0ca6091e6fdea8c934da0175679b0b566bf9dfa66690e0475b5970df13fc1d18`  `fixtures/acme/storefront/tests/orders.test.ts`
`73120a04bf45cf9687e2ed3ea9c4733e3fac86fb66b4045fec2e8d3e002b599b`  `fixtures/acme/team/handbook/.omni/rules/report-rounding.md`
`e41b65814173258daf5ad6cbfd625188ed5538d38f00c33e3de2d4f20e69d79e`  `fixtures/acme/team/handbook/README.md`
`fd2747cff36beb649d19f84428d60223e7d65ce9ceccbbd851a52c8589b3daa0`  `fixtures/acme/team/handbook/reports/period.py`
`8ee77a213792356477241cccf52e3d94b0caeea4b149fc251beb54e6b08bb3ed`  `goals.toml`
