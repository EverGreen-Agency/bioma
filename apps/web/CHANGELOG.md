# Changelog

## [1.22.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.21.0...bioma-web-v1.22.0) (2026-12-15)


### Features

* **univet:** flag de curva de aprendizado inicial, foco em leads e entrada de alcance ([faa8101](https://github.com/EverGreen-Agency/bioma/commit/faa81016704f21735928e5806c6d3dbb980475b9))
* **univet:** show learning phase band, strategy mix and campaign tags ([9801840](https://github.com/EverGreen-Agency/bioma/commit/9801840c04d8f79d7f38e6ae6227ddac4458d70d))

## [1.21.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.20.0...bioma-web-v1.21.0) (2026-12-15)


### Features

* **univet:** add monthly evolution, EG milestone and clean copy ([a8425be](https://github.com/EverGreen-Agency/bioma/commit/a8425be006b8ef581a9061fb13c0ca838d2bd8a1))
* **univet:** limpa KPIs redundantes do BI e expande relatório para 9 slides ([b2ab96f](https://github.com/EverGreen-Agency/bioma/commit/b2ab96f857b01256163716007286c920948e172a))
* **univet:** recorte oficial 28/09, evolução mês a mês e marco Entrada EG ([39d9594](https://github.com/EverGreen-Agency/bioma/commit/39d9594f0970f1f55d28ca55f16d324a094d7300))
* **univet:** reestrutura relatorio de marketing (7 slides) e limpa BI ([52e8e9e](https://github.com/EverGreen-Agency/bioma/commit/52e8e9e4a508437261a1084a974eafe15da2a88f))
* **univet:** relatório executivo de marketing, saneamento Loupes e audiência Ads ([abc5bcb](https://github.com/EverGreen-Agency/bioma/commit/abc5bcb63364601799a482858103ac976e01b63c))
* **univet:** simplifica KPIs do BI e expande relatorio para 9 slides ([05dd1d6](https://github.com/EverGreen-Agency/bioma/commit/05dd1d6912e37a0fd5ee1d64c3bb59adda53ca9a))


### Bug Fixes

* **univet:** compacta Bastidores em 8 slides e acelera cache de produtos Nomus ([90d7337](https://github.com/EverGreen-Agency/bioma/commit/90d7337e42ec988603fee6921ba6401682f1ae40))
* **univet:** compacta Bastidores em Plano 2027 e completa cache Nomus ([398d702](https://github.com/EverGreen-Agency/bioma/commit/398d7029a0425824bd8bacc990b65e417a17c326))

## [1.20.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.19.0...bioma-web-v1.20.0) (2026-12-11)


### Features

* **univet:** add source date windows, before-after impact slide and fix flex wrap ([7d51a03](https://github.com/EverGreen-Agency/bioma/commit/7d51a03868c05fcb56f3bebbca49b757afb6510e))
* **univet:** add source date windows, before-after impact slide and fix flex wrap ([825ff42](https://github.com/EverGreen-Agency/bioma/commit/825ff4272d75afa6b7c478007acb7e272a00e5a7))


### Bug Fixes

* **univet:** revert report PR 112 and guard nomus cache against 429 ([256f75d](https://github.com/EverGreen-Agency/bioma/commit/256f75de22667feb4039dfc45fd617bdc2cbf6ba))
* **univet:** revert report PR 112 and guard nomus cache against 429 ([6aaa56e](https://github.com/EverGreen-Agency/bioma/commit/6aaa56e254867af4dfde92763cfb693b136ec4e5))


### Performance Improvements

* **kommo:** batch webhook classification daily at 23:59 BRT ([f52b161](https://github.com/EverGreen-Agency/bioma/commit/f52b1611263b115edc9e1b7c832f11214d65161e))
* **kommo:** processar fila de webhooks em lote às 23:59 BRT ([bb62cb6](https://github.com/EverGreen-Agency/bioma/commit/bb62cb619da7909a0aba9dee0cbbf016d4daea6b))

## [1.19.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.18.0...bioma-web-v1.19.0) (2026-12-09)


### Features

* **univet:** add real-data executive report deck and clean portal tabs ([1066b0d](https://github.com/EverGreen-Agency/bioma/commit/1066b0d244c7f60882fac8b8d39f8a58e15eaff8))

## [1.18.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.17.0...bioma-web-v1.18.0) (2026-12-09)


### Features

* **eg-portal:** add chunked reevaluate rules endpoint and UI trigger ([317dc05](https://github.com/EverGreen-Agency/bioma/commit/317dc0588ee89c0443c2384cfce56487dd4cdbf2))
* **eg-portal:** botão em lotes para Reavaliar regras novas sem apagar histórico ([079f1cb](https://github.com/EverGreen-Agency/bioma/commit/079f1cb6cb2586d39dbf2f87899585b80609d16c))
* **eg-portal:** make reps network and internal contacts sections collapsible ([8a51698](https://github.com/EverGreen-Agency/bioma/commit/8a516987d30c15ee5402e8390abc457edc599338))
* **eg-portal:** recolher Rede de Representantes e Contatos Internos ([c22bd7b](https://github.com/EverGreen-Agency/bioma/commit/c22bd7b5bcd964c3e09356d343edea05183c942c))
* **eg:** allow stage classification from Incoming/01/02, lower threshold 0.75, force model recheck ([0c35293](https://github.com/EverGreen-Agency/bioma/commit/0c3529322c66be8233c24d429e1f2569aec02c19))
* **eg:** auto-reevaluate unwritten leads in background after vega calibration ([0cab265](https://github.com/EverGreen-Agency/bioma/commit/0cab265710d242b5f4ad4c3d1dc772f2d0bb2515))
* **eg:** destravar sugestão de etapas (Incoming/01/02), limiar 0.75 e reavaliação real ([1580e27](https://github.com/EverGreen-Agency/bioma/commit/1580e271dcce9f65d6af915885f7d3a409c60eb6))
* **eg:** distinguish bot vs human speaker and add 1-click Modal Vega switch ([be772a7](https://github.com/EverGreen-Agency/bioma/commit/be772a78968b37ca1fa11117e9ec5ea5597dbb38))
* **eg:** reavaliação em segundo plano no servidor com retomada ([550502d](https://github.com/EverGreen-Agency/bioma/commit/550502d79e36745face1439f30f58ac8b2aea6df))
* **eg:** reclassificação automática dos não gravados após calibração Vega ([ed3dd94](https://github.com/EverGreen-Agency/bioma/commit/ed3dd944e6b6407ca058e0704d8388567378bfd1))
* **eg:** remove 60-order cap, filter pending reconciled, smart pager ([128eff0](https://github.com/EverGreen-Agency/bioma/commit/128eff0ed29d3f3c6323f1aac40b454ba0a9543c))
* **eg:** restrict segmento to Dental/Medical and remove reevaluate button ([e3b2d43](https://github.com/EverGreen-Agency/bioma/commit/e3b2d43256491f66b32ca27d6c7e86a7fc77f72c))
* **eg:** restringir segmento a Dental/Médico e remover botão de reavaliação ([226f2bc](https://github.com/EverGreen-Agency/bioma/commit/226f2bc3993b65444d56e8d2290bede1bacc2284))
* **eg:** separar Robô/IA vs Atendente e alternar Modal GPU (laya-vega) em 1 clique ([79b1779](https://github.com/EverGreen-Agency/bioma/commit/79b1779f3d1fda785461e626f3b3f32084f6a4a9))
* **eg:** server-side background reevaluation with pause and resume ([d2eab78](https://github.com/EverGreen-Agency/bioma/commit/d2eab78ecc8326467ccf4287edb27930ae4c318d))
* **eg:** triangulação completa, filtro pendentes e paginação inteligente ([30e00f6](https://github.com/EverGreen-Agency/bioma/commit/30e00f69f28266e809cd3aa235320958f27301d9))
* **kommo-nomus:** add representative seed, two-tag scanner and rep triangulation ([44986ed](https://github.com/EverGreen-Agency/bioma/commit/44986edb85d88f93b903098303f9851f7998821b))
* **kommo-nomus:** seed de representantes, tags separadas e triangulação por consultor ([a1bac11](https://github.com/EverGreen-Agency/bioma/commit/a1bac1199278920effbeeec4fe00b73aea445182))
* **kommo:** background apply-batch job and KPI counter clarity ([d1b363e](https://github.com/EverGreen-Agency/bioma/commit/d1b363eef9b429ee455b321a810ab53be6d49176))
* **kommo:** gravação em lote no servidor (2º plano) e clareza dos contadores ([8276ba2](https://github.com/EverGreen-Agency/bioma/commit/8276ba2f18546da6741028f25d1311e4277d04a4))


### Bug Fixes

* **bi:** clean executive metrics and add Beauty cleanup ([d0c9297](https://github.com/EverGreen-Agency/bioma/commit/d0c9297c80d9ff8de5e65146d330214db37a475f))
* **bi:** saneamento do painel Dados reais e remoção do segmento Beauty ([4ab8cbc](https://github.com/EverGreen-Agency/bioma/commit/4ab8cbc5ff2e55ccb9f7d616158d43c64133dcbe))
* **eg:** corrigir redirect 303 do Modal na calibração Vega e exibir status no painel ([eef9b87](https://github.com/EverGreen-Agency/bioma/commit/eef9b8707802ce88c33e853691cb225f573bc0da))
* **eg:** follow Modal 303 redirects on Vega fit and surface status inside Vega panel ([9a7692f](https://github.com/EverGreen-Agency/bioma/commit/9a7692f41895439618fff941e4090589bcedefa1))
* **kommo-eg:** fila estável por chegada, filtros e barra do modo linha de produção ([fe0602c](https://github.com/EverGreen-Agency/bioma/commit/fe0602c3cf66a900f5cc3ced07960762eb61d649))
* **kommo-eg:** stabilize queue ordering, drawer nav and pending filter ([0644f7b](https://github.com/EverGreen-Agency/bioma/commit/0644f7b50aeb9c66ba9d611e076384d05c7c8b4e))
* **nomus:** remove Tier 5 territorial fallback from CRM triangulation ([2f51292](https://github.com/EverGreen-Agency/bioma/commit/2f51292090d38a45b1afe7e8735f28641146f26e))
* **nomus:** remove triangulação por território (Tier 5) ([a864588](https://github.com/EverGreen-Agency/bioma/commit/a864588596fa8d7ec3229c9c57d145d483782b49))

## [1.17.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.16.0...bioma-web-v1.17.0) (2026-12-06)


### Features

* **univet:** clarity in BI, rail nav, hd creative covers, lead nav and gemini AQ ([9f6afbe](https://github.com/EverGreen-Agency/bioma/commit/9f6afbee8c22a986ec03a4faa8fe032bd23f01bf))
* **univet:** clarity in BI, rail nav, hd creative covers, lead nav and gemini AQ ([f6a291e](https://github.com/EverGreen-Agency/bioma/commit/f6a291ec5eb9ba908f58211eb33c66b93f72922c))


### Bug Fixes

* **web:** unify horizontal bars in funnel stages and fix InlineBar ([7d33ff8](https://github.com/EverGreen-Agency/bioma/commit/7d33ff876f73b2c7ce5c0925f99365b4652844ea))
* **web:** unify horizontal bars in funnel stages and fix InlineBar ([cf13808](https://github.com/EverGreen-Agency/bioma/commit/cf138083761172dc409ed2e0149062476f873799))

## [1.16.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.15.0...bioma-web-v1.16.0) (2026-12-05)


### Features

* **univet:** store meta capi token encrypted per client ([0f8c3a8](https://github.com/EverGreen-Agency/bioma/commit/0f8c3a88aaf29b109489952027b0c667780abc26))
* **univet:** store meta capi token encrypted per client ([37cc5cc](https://github.com/EverGreen-Agency/bioma/commit/37cc5cc5ec3f4e8fedeef6dac82064601328614d))

## [1.15.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.14.0...bioma-web-v1.15.0) (2026-12-04)


### Features

* **api:** historico de toques, modelo de atribuicao e fila de conversoes ([22103b5](https://github.com/EverGreen-Agency/bioma/commit/22103b53a4b69f346ac17d761c4345db924a5a97))
* **api:** integrar Microsoft Clarity ao portal da Univet (site, SEO e GEO) ([754e17a](https://github.com/EverGreen-Agency/bioma/commit/754e17a789aa79e9cbf5ca26054209dc1ecae6eb))
* **web:** aba Site, SEO & GEO (Clarity) na Operacao EG ([d232781](https://github.com/EverGreen-Agency/bioma/commit/d232781aaaddd2745e5da59cbc052980fd0b7423))
* **web:** cobertura de origem, toques e conversoes na aba Origem dos leads ([771d2b9](https://github.com/EverGreen-Agency/bioma/commit/771d2b9cff01de9b125442a9d2a540dd5ca20497))
* **web:** mostrar atribuicao por horario na aba Origem dos leads ([c7576a4](https://github.com/EverGreen-Agency/bioma/commit/c7576a43b83a44d89ac9789bbc91d5d35660211c))

## [1.14.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.13.1...bioma-web-v1.14.0) (2026-12-03)


### Features

* **univet:** BI config tab, AI analysis, sticky header and media previews ([543c5b0](https://github.com/EverGreen-Agency/bioma/commit/543c5b0e9c53ef0ad504b95ab5302e50885702af))
* **univet:** BI config tab, AI analysis, sticky header and media previews ([b96d317](https://github.com/EverGreen-Agency/bioma/commit/b96d31706c4608044b14f3956774cf09944de82a))

## [1.13.1](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.13.0...bioma-web-v1.13.1) (2026-12-03)


### Bug Fixes

* **univet:** spacing, sources layout, Kommo stages and Nomus product names ([bc62de5](https://github.com/EverGreen-Agency/bioma/commit/bc62de5a27edb7b4f843b4b031b824aa38e9a833))
* **web:** restore Kommo pipeline stages and fix portal CSS spacing ([1fd127f](https://github.com/EverGreen-Agency/bioma/commit/1fd127f1e833ce095f22135f8605a179ea97fd24))

## [1.13.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.12.0...bioma-web-v1.13.0) (2026-12-03)


### Features

* **api:** move triangulated leads to Kommo won stage with ERP value ([b45bccf](https://github.com/EverGreen-Agency/bioma/commit/b45bccf195e87679917d680dcfa573a2a655eb69))
* **univet:** confirm Nomus triangulation to Kommo Venda Ganha + real price ([83679ac](https://github.com/EverGreen-Agency/bioma/commit/83679ac1732dda7b03167766ebac4f1f37d530cd))
* **web:** add validate-to-won buttons in triangulation audit table ([c1d3cb3](https://github.com/EverGreen-Agency/bioma/commit/c1d3cb36e9d1cc9cdf713a73253538884e4c45ef))

## [1.12.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.11.0...bioma-web-v1.12.0) (2026-12-03)


### Features

* **api:** add bilateral classifier guard and GA4/GSC summaries ([e42ae77](https://github.com/EverGreen-Agency/bioma/commit/e42ae7735fea97da0244fcbc49e64ac2ddd79fef))
* **api:** expose executive BI aggregates and segment filter ([9055b0e](https://github.com/EverGreen-Agency/bioma/commit/9055b0eaae27880d9855a833e5199197292ea6e2))
* **univet:** Etapa 2 BI - GA4, Search Console, GTM, triangulation and bilateral guard ([a493291](https://github.com/EverGreen-Agency/bioma/commit/a493291c9bfc3f7d1e19cb8be4e234ae9dbae95f))
* **univet:** executive BI upgrade on Dados Reais + creatives and IG profile sync ([958dadb](https://github.com/EverGreen-Agency/bioma/commit/958dadb663b554b9d114f83a0689913662eb3c35))
* **web:** expose GA4, Search Console, GTM config and triangulation BI ([8e0b4a4](https://github.com/EverGreen-Agency/bioma/commit/8e0b4a4c117d427a2fc025c4073a753686865759))
* **web:** redesign real-data portal with executive BI layout ([ec5d65d](https://github.com/EverGreen-Agency/bioma/commit/ec5d65d389a7590580f39db1ec436b1cdffc4ddb))


### Bug Fixes

* **univet:** corrigir header fixo, vega em standby sob demanda e tags TESTE ([#62](https://github.com/EverGreen-Agency/bioma/issues/62)) ([826e5e9](https://github.com/EverGreen-Agency/bioma/commit/826e5e9634d58402a5b3d015919b5f74f7396504))

## [1.11.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.10.0...bioma-web-v1.11.0) (2026-12-02)


### Features

* **univet:** adicionar modo linha de producao no portal e atalho benchmark ([b67b146](https://github.com/EverGreen-Agency/bioma/commit/b67b14659ff74f8e8b6685c4ad212904f49b7c04))
* **univet:** extrator cadastral multi-entidade (Lead/Contato/Empresa) para Nomus ([438ebc6](https://github.com/EverGreen-Agency/bioma/commit/438ebc62808c78addf3f68e498752a613cdfbd00))
* **univet:** permitir edicao e ensino de campos cadastrais livres no portal ([1ad2a33](https://github.com/EverGreen-Agency/bioma/commit/1ad2a3331f39b66c589367364221c5913c1234a3))


### Bug Fixes

* **univet:** blindagem anti-vies, modo linha de producao e schema multi-entidade ([03b8248](https://github.com/EverGreen-Agency/bioma/commit/03b82487fad2c00be716caff9b69a8d5b7b4a646))

## [1.10.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.9.0...bioma-web-v1.10.0) (2026-12-02)


### Features

* **univet:** cadastro dinamico de contatos internos e testes ([c64977e](https://github.com/EverGreen-Agency/bioma/commit/c64977edc209785735bb1f7f7c48bde32ed0b0d7))
* **univet:** filtro de contatos internos e feedback loop laya ai ([0911790](https://github.com/EverGreen-Agency/bioma/commit/0911790103b8444965ac23560dd010618ddb57fe))
* **univet:** infra Laya-Vega S3, benchmark A/B, transicao de etapas e fix Gemini ([9b2b559](https://github.com/EverGreen-Agency/bioma/commit/9b2b559f797f1a7f8e0d2bcb585590d9fca4d180))
* **univet:** recolher card conexoes e paginar pedidos triangulacao ([54bf738](https://github.com/EverGreen-Agency/bioma/commit/54bf738e4ca3ca313690c5c923b7fa672405eb34))
* **univet:** sugerir e aprovar transicao de etapas no funil pela laya ([c85b173](https://github.com/EverGreen-Agency/bioma/commit/c85b173f7f14fa91322421215fee13710c1fb893))
* **web:** adicionar painel de calibracao Laya-Vega e benchmark shadow no portal EG ([b5aa275](https://github.com/EverGreen-Agency/bioma/commit/b5aa27542985bd48a2af42ab1586d4c5b6072c39))


### Bug Fixes

* **univet:** usar pictograma oficial da univet e fallback de logo ([916557d](https://github.com/EverGreen-Agency/bioma/commit/916557dab85b6064cc7dce74f0984f8a462b5fc4))

## [1.9.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.8.0...bioma-web-v1.9.0) (2026-11-11)


### Features

* **univet:** filtro de exclusao de representantes na aba eg e expurg… ([b79658b](https://github.com/EverGreen-Agency/bioma/commit/b79658bdc42e4cafbcb3032b78eacb49703afb34))

## [1.8.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.7.2...bioma-web-v1.8.0) (2026-10-27)


### Features

* **univet:** auditoria de jornada erp-crm, tranca de ads e bloco de representantes ([421adf1](https://github.com/EverGreen-Agency/bioma/commit/421adf13b2a624a0e7c51db190382da33588b970))
* **univet:** unificacao da apresentacao executiva com dados reais do nomus erp e kommo crm ([88e3ee1](https://github.com/EverGreen-Agency/bioma/commit/88e3ee105bf52b9daa76ef5db64a5738bd97cc93))

## [1.7.2](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.7.1...bioma-web-v1.7.2) (2026-10-27)


### Bug Fixes

* **univet:** remover renderizacao duplicada de conexoes e saude de ca… ([3623590](https://github.com/EverGreen-Agency/bioma/commit/3623590965777a289a56fa366a5d712d1fc987ab))

## [1.7.1](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.7.0...bioma-web-v1.7.1) (2026-10-27)


### Bug Fixes

* **univet:** liberar acesso automatico a operacao eg para usuarios au… ([976845c](https://github.com/EverGreen-Agency/bioma/commit/976845c3aad187348179e730005cb8dd6e90b48b))

## [1.7.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.6.0...bioma-web-v1.7.0) (2026-10-26)


### Features

* **univet:** privacidade da operacao eg, selecao granular de leads e… ([9cead37](https://github.com/EverGreen-Agency/bioma/commit/9cead376f4593c8b0838366f28e870aeacf6e4ba))

## [1.6.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.5.0...bioma-web-v1.6.0) (2026-10-26)


### Features

* **univet:** integrar nomus erp rest e triangular faturamento no portal ([594f2cb](https://github.com/EverGreen-Agency/bioma/commit/594f2cbbae0897e37ff3cf77b31ac6fb26580809))
* **univet:** painel de midia direta no portal eg, ux em duas etapas e territorios nomus ([aa7672f](https://github.com/EverGreen-Agency/bioma/commit/aa7672f78e48ee9afe445065aa129a7e208936a0))


### Bug Fixes

* **univet:** paginacao e unsorted no crm, classificacao conservadora e limpeza ([77789f6](https://github.com/EverGreen-Agency/bioma/commit/77789f60923dd7884168345b84d6f4768c20dd9f))
* **univet:** tipagem do estado busy no portal eg ([345de96](https://github.com/EverGreen-Agency/bioma/commit/345de966bc88fcaada3c517e976ac245c7c4788a))

## [1.5.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.4.0...bioma-web-v1.5.0) (2026-10-19)


### Features

* **univet:** show map and funnel without leads, add rep coverage layer ([67f4499](https://github.com/EverGreen-Agency/bioma/commit/67f4499e416aa39809f6a759083a401ed885bf3b))


### Bug Fixes

* **univet:** eliminar simulacao e normalizar modelo da laya no kommo ([00bf051](https://github.com/EverGreen-Agency/bioma/commit/00bf051c735c9a08efe0585b1923fa9d56b63c13))

## [1.4.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.3.0...bioma-web-v1.4.0) (2026-10-14)


### Features

* **univet:** add entity lifecycle and API quota intelligence panel ([2a0d9c0](https://github.com/EverGreen-Agency/bioma/commit/2a0d9c0eea316a2fd9b75bcd648c53372d4b3cde))
* **univet:** add live Laya AI inspector for real lead diagnostics ([c41367e](https://github.com/EverGreen-Agency/bioma/commit/c41367e52d44753b5fe11f501d26a9ff7478ce3a))
* **univet:** add test history reset to support clean CRM baseline ([09614b6](https://github.com/EverGreen-Agency/bioma/commit/09614b61a8e8d1725b7eccd8f8f49eb7873ddbb5))
* **univet:** implementar simulador laya ai e feed em tempo real no portal eg ([086da40](https://github.com/EverGreen-Agency/bioma/commit/086da4033eab616ead6b0d190c83f8b001115771))
* **univet:** implementar simulador laya ai e feed em tempo real no portal eg ([f132c65](https://github.com/EverGreen-Agency/bioma/commit/f132c65f4cc19f8f7fe9b7dae82e60dafdf7aa2c))
* **univet:** remove simulator and enforce minimalist UI without emojis ([9910af3](https://github.com/EverGreen-Agency/bioma/commit/9910af348af80ae33ea41477d3f61aeba43566fe))
* **univet:** remove simulator and enforce minimalist UI without emojis ([7907fac](https://github.com/EverGreen-Agency/bioma/commit/7907facb2deac3a5f55cceb9aa206a1a67f971eb))

## [1.3.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.2.0...bioma-web-v1.3.0) (2026-10-14)


### Features

* **univet:** liberar acesso sem chave ao portal eg e registrar estei… ([e13612d](https://github.com/EverGreen-Agency/bioma/commit/e13612d08e7d6f14abf83a6a93957b376b118ce3))
* **univet:** liberar acesso sem chave ao portal eg e registrar esteira de bi ([773f9ac](https://github.com/EverGreen-Agency/bioma/commit/773f9acf73668e93f137450bea0abe8b53d497be))

## [1.2.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.1.0...bioma-web-v1.2.0) (2026-10-13)


### Features

* **univet:** portais de dados reais e operacao eg com deduplicacao e classificacao ([c32c467](https://github.com/EverGreen-Agency/bioma/commit/c32c467c61e5eb304a2e01005cffa594fccddc6f))

## [1.1.0](https://github.com/EverGreen-Agency/bioma/compare/bioma-web-v1.0.0...bioma-web-v1.1.0) (2026-10-13)


### Features

* **kommo:** painel de dados reais, deduplicacao real e correcoes de ci e deploy ([362646b](https://github.com/EverGreen-Agency/bioma/commit/362646b1e2d35e39a959559a4ef2afc8acd038f5))

## 1.0.0 (2026-10-12)


### Features

* **ai-control-plane:** implementar provedores gratuitos, orcamentos e hash de execucao ([8e4d744](https://github.com/EverGreen-Agency/bioma/commit/8e4d74442811530900b62adea5e2a8f43bc75b70))
* **presenca,seo:** persistencia editorial, snapshots dataforseo e controle operacional de ia ([020f636](https://github.com/EverGreen-Agency/bioma/commit/020f636a6a0a4710f4455964b09340b46cc2a8f8))
* **presenca:** transformar operacao social com esteira, mockups e handoff ([fbb0436](https://github.com/EverGreen-Agency/bioma/commit/fbb0436927adad1bdccf32e443b98d2198765671))
* **studio:** add malleable social studio with CRAFT framework ([96a1dc9](https://github.com/EverGreen-Agency/bioma/commit/96a1dc9d0b5e22d52e11b2215693902791de5957))
* **univet-web:** adicionar apresentacao e documentacao da univet loupes ([afdcf7d](https://github.com/EverGreen-Agency/bioma/commit/afdcf7d5c30326b2a5009171502563e181405217))
* **univet:** adicionar cockpit executivo bi e corrigir build web ([2832fc1](https://github.com/EverGreen-Agency/bioma/commit/2832fc1f53f7219f717cc73652cc937edb673255))
* **univet:** adicionar integracao nomus n8n e painel de higienizacao kommo ([d6f2370](https://github.com/EverGreen-Agency/bioma/commit/d6f23709fc01ac68c36a51377ef14928a17287a6))
* **univet:** isolar portal executivo bi fora do app-shell bioma ([6ea0f0e](https://github.com/EverGreen-Agency/bioma/commit/6ea0f0ef6cc1c06197dbf3de188c4d46c99d716a))
* **univet:** reconstruir portal de bi com dados ponta a ponta ([cb8c772](https://github.com/EverGreen-Agency/bioma/commit/cb8c772cded1a12a976d29c048c53fbe78d699c3))
* **univet:** unificar bi executivo continuo com operacao bruna e catalogo optico ([df85df9](https://github.com/EverGreen-Agency/bioma/commit/df85df935cdf21b44737e4e1345c097e21a511e8))


### Bug Fixes

* **ci:** compatibilizar import bioma_worker e atualizar contrato openapi ([aacae1d](https://github.com/EverGreen-Agency/bioma/commit/aacae1d0a821ca8711785a8c47ca73b46503bf0f))
* **ci:** corrigir on conflict do performance_seed e restaurar rewrites no vercel.json ([a3ccd9d](https://github.com/EverGreen-Agency/bioma/commit/a3ccd9d3b4e6d63cb180be0bd5f4874faa7bf301))
* **ci:** corrigir prefixos do vite proxy, copilot plan e seed knowledge ([00874ea](https://github.com/EverGreen-Agency/bioma/commit/00874eae479f44a46da0c3803aef93cbea8cd510))
* **univet:** estilizar canais e motivos de perda e remover portfolio optico ([9bbc346](https://github.com/EverGreen-Agency/bioma/commit/9bbc346444e1de57178fee9cb97504ad0f18b63e))

## [0.7.0](https://github.com/EverGreen-Agency/evergreen-ai-os/compare/bioma-web-v0.6.1...bioma-web-v0.7.0) (2026-08-11)


### Features

* **ai-routing:** adiciona suporte a openrouter, deepseek e configuracao de harness tool calling ([bf738c4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/bf738c4abc1fda6f637310d23c41240c347d1a4c))
* **copilot:** adiciona conexao de sessao web para providers de IA ([8faed18](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8faed18b15e095ff45236640a83950b4fbbf629e))
* **web:** integra modulo de whatsapp multi-provedor nas configuracoe… ([2bd0829](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/2bd08293f432b00df7775a163e8d70b3b361f8c0))
* **web:** integra modulo de whatsapp multi-provedor nas configuracoes da empresa ([c89f5ac](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c89f5ac87905a100a5e3f50f0c249d1ae0570f91))


### Bug Fixes

* **copilot:** esclarecer mensagem de previa local direcionando para Configuracoes -&gt; Empresa ou Operacao EG ([988cc31](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/988cc31bed3766b2990655918166024e8c1f3b34))
* **web:** atualiza tipo provider em createAiProviderAccount ([44eb37d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/44eb37df0b57489870b13455a1af2f9ac17a1483))
* **web:** corrige tipo de channelOptions para openrouter e deepseek ([249e9be](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/249e9bef69a75f2bc6761f32e793a31bbec92953))

## [0.6.1](https://github.com/EverGreen-Agency/evergreen-ai-os/compare/bioma-web-v0.6.0...bioma-web-v0.6.1) (2026-08-08)


### Bug Fixes

* **cockpit:** ocultar Vitorias esconde o CARD, nao so o botao dentro … ([90ec56b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/90ec56b31c1dbda8fbc503867e84b22e7e7aad22))

## [0.6.0](https://github.com/EverGreen-Agency/evergreen-ai-os/compare/bioma-web-v0.5.0...bioma-web-v0.6.0) (2026-08-08)


### Features

* **integracoes:** exibe guia de integracao em modal portal centralizado com backdrop ([9a0a01f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/9a0a01f053140f2fdac7360bfb82e305569c4883))
* **metricas:** "IA Insight" passa a ter IA; guia vira janela cheia ([5d5eb9b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5d5eb9bc67b6ed3e4ed000bc7d750141986105a9))
* **prova:** uptime medido por fora, coletado e exibido em /operacao/prova ([5e691d6](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5e691d61ab8b142fe604f3fb5a1944e7a070857d))


### Bug Fixes

* **acesso:** ocultar um modulo agora vale no Cockpit tambem ([828c3ef](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/828c3efe4f2fd022c6a74447b737af212e5f4a5d))
* **integracoes:** guia ocupa a tela e distingue conta sob MCC/BM de conta avulsa ([83b4689](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/83b46891233cb40c9188e948f0db56361ad3518e))

## [0.5.0](https://github.com/EverGreen-Agency/evergreen-ai-os/compare/bioma-web-v0.4.0...bioma-web-v0.5.0) (2026-08-07)


### Features

* **acesso:** visibilidade em 4 niveis — organizacao, equipe, usuario, preferencia ([7e8c585](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7e8c5857eef50d04e846640288168f27b6da8db5))
* **convites:** convidar pessoa para o time da EG, ja dentro da equipe ([04a9e85](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/04a9e85a522fad908eae2aa2ed3f5322bfcfff71))
* **estudio:** a vista dos artefatos substitui o formulario como porta de entrada ([85fc566](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/85fc566428ec2f478bc64fca7bcd00880495aedc))
* **estudio:** artefatos com procedencia e versionamento (decisao 8) ([847be73](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/847be73a4f86409f6bcfa4017bdc46d18359e369))
* **estudio:** botao "Salvar no Estudio" fecha o item 1; worker roda como cron ([e3ee838](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e3ee838b45fe43be2d5b3baa6bc01f19bfe8c164))
* **estudio:** resposta do copiloto vira artefato, com procedencia deduzida ([b0509e7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b0509e7c45a7bfe4cb3c55e6ea74256c6fa87f56))
* **github:** issue fechada SUGERE conclusao da entrega (decisao [#9](https://github.com/EverGreen-Agency/evergreen-ai-os/issues/9)) ([f53fd3d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f53fd3d9c30aa5eeb250a3e921437ef0fe9f7b41))
* **integracoes:** tudo em Configuracoes -&gt; Empresa; env diz QUAL variavel falta ([413500d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/413500dd848df1f614f6a57d24903e1f1a001768))
* **integrations:** adicionar suporte ao ChatGPT Ads (OpenAI) no worker e painel de integracoes ([b3fa25a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b3fa25a2ef0aa1ec83a48c4f14bfe60fc50d7581))
* **mcp:** servidor MCP remoto para conectar o Bioma ao ChatGPT Web ([f4c8790](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f4c87905fc19ebb1e460e12988594966105abf42))
* **operacao:** integracoes da propria EG em /operacao/integracoes ([f0a41df](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f0a41dfe1ec1c60d57b431293165584e055142c9))
* **performance:** conexao pertence ao workspace; visao geral respeita preferencia ([0235ed6](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0235ed6a594db4d3f526bc5dc98fb7bf3e0375b8))
* **tasks:** criacao inline, agrupamento por status, navegacao e drag and drop ([384af49](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/384af49c96310b09058911e3ba4c691317b97965))
* **workspace:** EverGreen Internal removido; workspace vira a ancora ([6c84a8a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6c84a8aa3346c80bd34ecdc2967e7ac1bf2fb443))


### Bug Fixes

* **auth:** sessoes duplicadas na tela de dispositivos autorizados ([e61fa47](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e61fa47606e2a9ac94a75d478cb15847fb480225))
* **integrations:** adicionar icone de marca OpenAiAdsIcon para alinhar tipagem ([acb0b52](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/acb0b52cb19b34a92a8ae19346a625dc1a47673f))
* **integrations:** importar icone Bot para o card do ChatGPT Ads ([282dcec](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/282dcec6ef76a734aee6fa6bb48fcef879f8f9ca))
* **sync:** agendador enxerga a midia da propria EG; Operacao EG fixa no seletor ([30fcaa0](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/30fcaa0ff907af14c2c47e3fb110ceebac38e2eb))
* **ui:** substitui 27 tokens CSS inexistentes pelos reais (268 ocorrencias) ([ad0f1ff](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ad0f1ffcb0a2d100fff9c549c7854c5c09bff270))

## [0.4.0](https://github.com/EverGreen-Agency/evergreen-ai-os/compare/bioma-web-v0.3.0...bioma-web-v0.4.0) (2026-08-05)


### Features

* **tasks:** adicionar tooltip de de-para nas colunas macro do kanban ([69c609d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/69c609d0516fa23aae41bc4ce8fd1eb5a0dbb683))
* **tasks:** exibir dinamicamente abas de disciplina conforme projetos do cliente ([681c38a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/681c38ad6a4c78fbe4713a1ed899a2fb9a7d0139))


### Bug Fixes

* **client-hub:** remover plano de 90 dias, briefing estrategico e filtros rapidos desnecessarios ([6ea1e83](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6ea1e83643b2026038613c9d41611aeb1981709f))
* **settings:** corrigir layout da aba de acessos por empresa ([00992b5](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/00992b5f84a066a8c8b3fc7750885a0dc65c1e2c))
* **tasks:** atualizar tipagem do TaskCard para aceitar status detalhados ([581d35c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/581d35c1ea2099a55a81ec247a166bf107a3a5db))
* **tasks:** corrigir erro de tipagem no icone de tooltip do Kanban ([e05b411](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e05b411767f0301c28239118fe966fb0a8c0dfc4))
* **tasks:** padronizar status por disciplina e corrigir estilos de dropdown ([bdbc156](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/bdbc156c64c56f87e0472f933c55dbb9c46843a4))
* **tasks:** sincronizar colunas do Kanban com os status das disciplinas ([fe9b9b9](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/fe9b9b99a2b6903fd3459e703891f5867bc04ab4))
* **web:** corrigir z-index e conflito de overlay do drawer de criacao de tarefas ([d70134b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d70134b0045275efbac3610ab616ab132919f05e))
* **wiki:** automatizar carga inicial dos manuais, sanitizar titulos e eliminar scrollbar horizontal ([7211341](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/721134160c1b3314d2a8cd8f5530c64be2409c0e))
* **wiki:** higienizar titulos de manuais, adicionar exportacao md/txt/pdf e melhorar leitura markdown ([d0d1b39](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d0d1b396c8e3be317c2c327a3e81ef80347ee7f3))

## [0.3.0](https://github.com/EverGreen-Agency/evergreen-ai-os/compare/bioma-web-v0.2.0...bioma-web-v0.3.0) (2026-08-04)


### Features

* **admin:** renomear rotas legadas e adicionar endpoints para edição de documentos ([d2945c8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d2945c898e049c87f2f1de17b30e3abad7b0085a))
* **analytics,whatsapp,pdf:** consolidar integracao real de midia, disparos WhatsApp e exportacao de relatorios PDF ([acedb0b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/acedb0b4eedc38cfe61d12bbbd9f42ba8466bfb0))
* **api:** add commercial lifecycle and sales copilot ([3cc9a35](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3cc9a3596fa1a4bec3267e5681bb15648722fc95))
* **api:** add structured proposal briefs ([06e183f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/06e183fd36874bca8f5226a9d9c66aaf74675358))
* **api:** create legacy endpoints for architecture and phaser office, integrating UI ([33b1f4d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/33b1f4d3baf41e6d6865593178a6800a4c5e541e))
* **api:** create legacy endpoints for tech radar and idea bank ([c0f7ca9](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c0f7ca9a7c09ca23c8a527f7d924bf6b64816fba))
* **auth:** implementar opcao Lembrar Deste Dispositivo com sessao de 30 dias ([cdcf380](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cdcf380638fd3adad91ce11a00f39930c5fd8422))
* **auth:** implementar pre-hydration instantanea, rolling sessions e gerenciador de dispositivos ativos ([31c946b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/31c946b9756d5de1326afa0db7cebf00daa622f9))
* **auth:** implementar tokens de acesso pessoal (PAT) para apps externos ([ede2b79](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ede2b79ec74949a4edba96deae9265a3c3f1967a))
* **bioma-web:** add portfolio navigation views ([a4ac5e1](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a4ac5e1f07ff048f8c3832ed6b6f39bb2fb32075))
* **bioma-web:** apply brand asset structure and favicon ([90e793e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/90e793e84565c05817128815e4e9b8963e8e0f26))
* **bioma-web:** enforce client hub boundary ([aa0a020](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/aa0a0201c265531c909e3be8b6f637416e3081c3))
* **bioma-web:** improve avatar cropper ui with styling and zoom slider ([ba8713e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ba8713e7a5dd29be646b79eeb9d3c604831a065c))
* **bioma-web:** moss dark theme with EG design tokens ([92a698f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/92a698ff34dd9d36dc1d6306b42d5158f7053033))
* **bioma-web:** recharts trend chart in analytics demo ([c9707e4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c9707e48cd6a57730d3420e8209d13a39536991e))
* **bioma-web:** restore EG workspace navigation ([f66cd67](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f66cd67ee0f5fbea9aba9b11e54d99eafa506983))
* **bioma-web:** split views and add HM-inspired experiences (antigravity baseline) ([c52349e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c52349e8ca615fdcea5f66ae8bce3e95ef6e9c69))
* **bioma-web:** structured briefing and brand book from real artifact content ([0d208b0](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0d208b0e67c55cdfc5eccac31abcca35f563dc0d))
* **bioma-web:** update settings visual structure, avatar crop and sidebar integration ([fbd8337](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/fbd8337b0c94e3c7ad028410a9c84c88ce178503))
* **bioma:** aba Integracoes 100% real (fim dos mocks) ([12385ca](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/12385cacb0c91f347755898d53ca4772c85afcda))
* **bioma:** add AI content studio ([85bb410](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/85bb410d67049e29588e7c03b2a2f3015f791649))
* **bioma:** add approval workflow ([52b6ce6](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/52b6ce6ab14b622dfcf3df4994b9ce1a8932c5ba))
* **bioma:** add clickup sync bridge ([3fd90ef](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3fd90ef565057fbefa09cb38ec97ccbcd8c6b1d5))
* **bioma:** add client hub data flow ([8ac57e8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8ac57e88dbbd0a32c860c17810048422c35c6d10))
* **bioma:** add editable mvp operations ([5439f46](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5439f4668a35d40362cb9bb9a0b43ea6c63af036))
* **bioma:** add multi-provider AI control plane ([d57976e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d57976e7fa49c13d6ae377562c34972502b3c207))
* **bioma:** add workspace API adapters ([e0bb519](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e0bb519a385fe2dd2011cb3aeac5a776f8fda975))
* **bioma:** add workspace teams and authorization ([a007d46](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a007d46ea5775761434258e30383767394a533f0))
* **bioma:** certificações (MOD-CERTIFICACOES-001) + ADR Autentique (MOD-CONTRATOS-001) ([c244e82](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c244e823c2333647009caee914b0f1335fca9676))
* **bioma:** connect commercial views and railway deploy ([15af53f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/15af53f29efc9d376e41e4460c297241e1ee6203))
* **bioma:** convite de usuario cliente (AUTH-001) e feature-gating por organizacao ([e810352](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e8103527307f74e19c36bffe2f4518beb1a2574d))
* **bioma:** Google como vinculo deslinkavel (AUTH-003) e limpeza LGPD ([0e810e7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0e810e7f03248c7c9abd37cf9dbba85bbad259b5))
* **bioma:** migrate performance workspace context ([a11e018](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a11e018fe186b178a5b22b05a3e7466c2959b382))
* **bioma:** módulo de logística de kits (MOD-LOGISTICA-KITS-001) ([70cff93](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/70cff938e343fee724999e466aa31eaf805e87b4))
* **bioma:** módulo de RH — rampagem, satisfação e carteira de gestor (MOD-RH-001) ([7e74819](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7e74819a8168cab5164cc5ab40cd66312b852663))
* **bioma:** mural de vitorias com deteccao automatica e microfone no copiloto ([8a0b532](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8a0b5329ea195219ea85070b1f49af0b0bc727e9))
* **bioma:** performance deep pages, bundle splitting, and file storage ([058fc42](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/058fc42ad59a6bb36f4b8fb79cc1efa7819e38f6))
* **bioma:** persist authorized workspaces ([a459428](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a459428472e0009a08ecc64aa28b20d5b691ec8f))
* **bioma:** prepare staging deployment ([5132707](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5132707d964e670f30071162f8104ef22fe5c96a))
* **bioma:** Raio-X comercial, IA multimodal, Ads sociais, WhatsApp, squads autônomos, brand book, calendário editorial e MCP ([5c6117e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5c6117e8f7bb749c67c24d3b7940726304008a62))
* **bioma:** recuperacao e rotacao segura de senha (AUTH-002) ([0453dfb](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0453dfb43a4394fd8dd44788556e38a5f716d556))
* **bioma:** remove clickup_task_id/clickup_folder_id do schema ([180bdb2](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/180bdb2c7c90fcd062488d2ecd85c3b9d5c2730f))
* **bioma:** retire ClickUp adapter (INT-CU-RETIRE-001) ([9f79bec](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/9f79bec9f5123547a8ff5560772749d3c83854d8))
* **bioma:** scaffold mvp app ([8587eec](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8587eec43691e264628665320eccfa9f851e90db))
* **bioma:** sync real de Meta Ads e LinkedIn Ads (MOD-BI-SOCIAL-001) ([be7531d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/be7531df167d1dd4374bc6569e50b6af295f8b0f))
* **briefing:** rascunho gerado a partir dos sinais reais do cliente, com fontes usadas e ausentes explicitas ([0899538](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0899538b1338fb5dcd494f0f6b1dbb54162232df))
* **clients:** add delete client functionality and fix settings view scroll ([4f4d715](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/4f4d7158c790e0176471ef6a9152d65cfdffe53c))
* **clients:** adicionar status Projeto Concluido para sprints pontuais e flexibilizar entregas iniciais adaptativas ([a87f2cd](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a87f2cdd26e1b0eacc086173f5dbda6c912998df))
* **clients:** responsividade do grid, aba Score com Raio-X EG completo e melhora de espacamentos ([2b4d9c0](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/2b4d9c067c78406e4499c3d76410108997a22d64))
* **clients:** wizard de novo cliente com módulos e onboarding ([8d4fb52](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8d4fb5251876d26f998c628499d6fb474cd60f21))
* **cockpit:** integracoes sem sincronizar e prospects aguardando aprovacao entram no painel de acao ([9cc363d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/9cc363defc576c3b71a16f98f6e8c302695a0c1b))
* **cockpit:** meta de leads e verba do mes por cliente, com percentual atingido no rollup da carteira ([88a4f47](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/88a4f47741903c67b649206bc40ec2db6de17aa0))
* **cockpit:** rollup executivo de performance da carteira (investimento por canal + leads por cliente) ([45cdaa5](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/45cdaa5f196c3671029d76aa2fbb35c85ec09231))
* **cockpit:** tornar o painel do admin EG acionavel e corrigir contagens ([50e7b73](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/50e7b73986a964ab29fe5b96bec44aa20f07a755))
* **conhecimento:** engenharia e arquitetura saem do disco para o Postgres, ultimo bloco preso ao monorepo ([f7038db](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f7038db0f48e14eedc8cb515e70850ab7b0399a2))
* **content-ai:** retrospectiva de conteudo, banco de ganchos e geracao de roteiros sem briefing ([0ea2113](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0ea21139c85669caf6951f6dc72238dc80c0dec5))
* **contracts:** gerar contrato tipado a partir do OpenAPI ([24293fa](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/24293fa6e074c4c94e1b0185e67fa2c60a692823))
* **copilot:** destacar Copiloto de Vendas em menu proprio e refatorar UI de inputs e botoes ([1a22edf](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1a22edf7400928f4ddb1ae2be35f5e573f2bcce7))
* **copiloto-vendas:** importar transcricao real do Fathom para a sessao, idempotente e exigindo consentimento ([df11b7c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/df11b7cba330fdcc99d8e15c2cc6853e4bd911cb))
* **copiloto:** anexar imagem, audio e documento; markdown na resposta e aviso de previa ([82b8ce8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/82b8ce8d3b5cf2d6079747b6e3ce5feccd6f0797))
* **copiloto:** comando / dentro do chat da tarefa, com acoes aplicadas e fontes citadas ([33f1574](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/33f1574a87c16e07c71b3c930e7a1c8c259a1e7f))
* **copiloto:** conversa continua e trilha auditavel por execucao; fit score deixa de ser inventado ([56e8017](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/56e8017fa9adae44ac89164ec233f18bde4c8a7e))
* **copiloto:** painel fixo com Ctrl+K e estudo de plataformas para decisao build vs. buy ([cdc31a9](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cdc31a9d4dc39d63f4c4e561016d01476b36a467))
* **estudio:** placar de aprendizado comparando roteiros da IA com o resto da conta ([b2402f8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b2402f817db12f9a2ae8592fd00855f58bd286ca))
* **front:** aba unificada de personalizacao do copiloto com contadores do que espera revisao ([c1efa66](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c1efa66bd605d9dbed31d8aba8930eca155a2aa6))
* **front:** fila de melhorias com origem, evidencia e conversao em tarefa ([8d2f1d8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8d2f1d8a01cf7e75345936290ecd4f0fb4f9ac3d))
* **front:** paineis de planos do copiloto e liberacao de features, no escopo global e do cliente ([c30eb02](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c30eb02f44ca5634fde1d389718a4b52d126687b))
* **github:** escrita idempotente de issues com confirmação HITL (PROJECT-GH-002) ([56a928f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/56a928f22697c8602f0a9c14cee8dd44b8aed641))
* **github:** project tech activity read-only ([57e5c9a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/57e5c9ad861a3c0ffb46a85f5751c0d3e4f37c87))
* **integrations:** conectar Google Meu Negocio, Google AdSense e YouTube organico ([3a31a37](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3a31a37352df4f7953f56da794911cf221f515e8))
* **integrations:** conectar TikTok organico, TikTok Ads e LinkedIn organico via OAuth ([539fa69](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/539fa69a450087d48ee0babc77d90f6454363f9e))
* **integrations:** finalizar integracao real de midias Meta/Linkedin, automacao WhatsApp multiprovider e relatorios executivos PDF em Analytics e Propostas ([1dd0946](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1dd094673b5fc2d3a8493858636b2c275b70e934))
* **integrations:** guias de conexao por integracao, RD Station CRM, HubSpot e correcao do card multi-conta ([d8ea324](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d8ea324423e403ffeadb4ba5b19031e024a6f5b5))
* **integrations:** implementar varredura de midia real Meta e Linkedin, automacao WhatsApp e exportador de relatorios executivos em PDF ([af27bb7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/af27bb788d5f2169c88b79a2b0d695ab168677bb))
* **integrations:** import all clickup spaces and templates, add sync toggle switch ([5b6ffdc](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5b6ffdcc002f9ca6dfbf31a6223b5ed2e4dd9695))
* **integrations:** padronizar badges, configurador interativo de plataformas de freela e integracao financeira de gastos ([3a3f767](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3a3f7676b33b4672e97a67f8be0ef04e2aa6fbbd))
* **memoria:** telas de memoria global (Operacoes de IA) e por cliente (Contexto), fila de revisao de skills ([a8e6f5f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a8e6f5fd4d051dedc5b123609c1cbe4dd8c646a9))
* **navigation:** mover Planejamentos para menu proprio e reposicionar seletor por pagina ao lado de proxima pagina ([82edf93](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/82edf9339d4c9784a6e2015a6e7aead88e68c12c))
* **onboarding:** execute assisted setup squad ([fd9b26d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/fd9b26d2b08445716a04cef4b2491763979e426c))
* **planning:** add versioned strategic intake ([3b67673](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3b6767344e79eca8e4492330f9e0983211152a0e))
* **projects:** add candidate backlog approval ([81538e3](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/81538e39d93655294978e565434b66389f3c3d41))
* **projects:** add native contract scope engine ([da3e083](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/da3e08331bdb9a663c6f41acf8a6686ef35ad74b))
* **projects:** add technical planning context ([3762181](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/37621810ab184b86ffe8c977242c719f09800a7b))
* **projects:** track technical delivery phases ([6cb2e05](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6cb2e05abfb503d2fead58f986c4c6eefe91a220))
* **proposals:** adicionar painel de Big Data e Inteligencia de Conversao de propostas ([af524a8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/af524a89a8cd1135f1f51e145ce7ba8b02b1d928))
* **proposals:** adicionar varredura manual instantanea de oportunidades com antiduplicidade ([e54c992](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e54c992be537133553bf3143fd66f0edcb20e1a2))
* **proposals:** implementar avaliacao contextual de vagas com IA baseada no banco de competencias e squads ([cdefc1f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cdefc1f599ea8c4e7490079ca4318b670a597f0f))
* **proposals:** implementar engine de auto-vigilancia e auditoria automatica de perfil por URL ([8552540](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8552540a5a3ab016badcc20c7194d023430bad55))
* **proposals:** implementar injecao automatica de cases e inventario de gaps tecnologicos ([6f4a614](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6f4a614f75cc0cd0bf0f8d9afe2819c5560c790b))
* **proposals:** implementar motor financeiro de ROI, CAC e custo por proposta por plataforma ([307f86c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/307f86c26bbd02ad2662c87ad196d19874023744))
* **proposals:** radar de oportunidades automatico e gerador de propostas comercial com IA ([680a322](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/680a3221ed2a6e4e305f960ef7b362dca73cab00))
* **radar-local:** import de planilha sem custo de API, sinais de rescan por place_id e abordagem calibrada pela pesquisa de mercado do nicho ([e3a1ffd](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e3a1ffd302f392ebf8b726c28f9ca71ec9586a2e))
* **radar-local:** prospeccao de negocios locais via Google Places com auditoria de presenca e aprovacao humana obrigatoria antes do outbound ([14b3a0a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/14b3a0a25bb1210d252658df90e4a769f96b44b4))
* **radar:** adicionar busca, filtros de plataforma e score, paginacao e reorganizar botoes no radar de vagas ([a4c8082](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a4c8082f698e3dd731aac31d9f9a0d52f4f1694b))
* **settings:** adiciona upload de foto de avatar, novos campos de perfil e renomeia aba de integracoes ([6589147](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6589147383ed90aa64449d4e41189ac11127794a))
* **tarefas:** operacao interna da EG, responsavel, projeto e subtarefa na UI ([1cf5fff](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1cf5fff1238560eb4b7959da8353e82d1aa17b70))
* **tarefas:** projeto e subtarefa na API, comentarios, criar tarefa em todas as visoes ([30371d4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/30371d47667ad1a746f0a110f1cbad501cccd9c7))
* **tarefas:** visao Gantt para qualquer frente, filtros rapidos e data de inicio ([b995e07](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b995e07792dd03152de89d1f3186edc170ffc036))
* **tarefas:** visibilidade por tarefa, filtrada no backend, para separar entrega do cliente de trabalho interno ([2c512dc](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/2c512dc7e7132baad9ba6cd1e8c74dcc9a50aaef))
* **tasks:** add calendar view, subtasks, recurrence, and task dependencies ([e29295f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e29295f28c29737866dd22efac000cb4890c1b7b))
* **tasks:** implement clickup-like task management and custom fields ([97982ef](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/97982ef3715bc061a6cabe5a4da13eae2a06926c))
* **teams:** version portfolio manager ([7d0bc3a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7d0bc3a8770590a534d99452c42effceefff117f))
* **tech:** publish github activity to client hub ([188a45b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/188a45b9a9e5bfb078dd101b6db547f3746e8148))
* **ui:** adicionar formulário de nova ideia no topo do banco de ideias ([1998f50](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1998f508e3c43a747eab1ea71a0fc9a51f02325a))
* **ui:** create Integrations tab with MCP-like cards ([997cb93](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/997cb93649cbb877d4f23ec397f1d934e6af033d))
* **ui:** cria rota e pagina dedicada para ClientHubView e corrige auto-select de clientes ([f065e40](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f065e40f98d7026563abe15eded2be970e01a8b6))
* **ui:** implementar modo de edição para specs de engenharia e ideias ([7a1d44e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7a1d44e6a4ce96e48ef8cc02c7fed6edeb9d4f3c))
* **ui:** nest integrations under company profile tab ([78c2b25](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/78c2b254ce7720ccfbfefe2e54764280621fc061))
* **ui:** redesign settings and CRM modules, remove legacy clients ([57b1d47](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/57b1d47cbd44a85d999bc45be85c02ff50e1d365))
* **ui:** refatoracao do admin dock, drawer e botoes e correcao css do score ([1dafef6](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1dafef65ca2e078cfb1b2059fc694308fa3d6882))
* **vault:** add encrypted client access vault ([ad9d679](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ad9d6791eda14500a2b2e40ed306d3f65f827db6))
* **vault:** cover operational access fields ([49f7a41](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/49f7a4114c622a9a7e20beceb021135b048da0fd))
* **vault:** expose company access vault ([e868906](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e868906d0f5a287145fd23c6c41554927d5d18df))
* **web:** add AI operations and finops dashboards ([58855bf](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/58855bf51b000982b378c8c6f55cf2ad0cf1d429))
* **web:** add client context onboarding ([c721f48](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c721f4837d156e9cfa9af23a03afae6e3e36b726))
* **web:** add commercial proposal wizard ([3a9a011](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3a9a011b31639ae527765c8601d865a6783f7d84))
* **web:** add live meeting copilot workspace ([cd023a7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cd023a702e73372a6cda0cb0e621c60b48e8fcc9))
* **web:** add market research studio ([a6b573d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a6b573d566e2fffb0ad75ddbaedfac4422e075c5))
* **web:** add proposal lifecycle and copilot workspace ([4300e49](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/4300e496fee3c9fd872049b950e7dcf2afc61367))
* **web:** configure react-router, zustand, react-query and vite proxy port ([a977fad](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a977fad9e5f74e537872fce5b96131faf92bd0b6))
* **web:** connect client wizard to project plans ([794154e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/794154ebbfe47e3228083b2764bfbc6172162ad2))
* **web:** enhance engineering module UI with markdown rendering and tabbed layout ([b16ba59](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b16ba59554b1aab60690346aea8033438b89f88f))
* **web:** guide tech project planning ([cc162c9](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cc162c9988a67828c5fcf27eb7b6e6afb83a17a2))
* **web:** replace ContentView with WikiEgView to establish EG wiki ([579f49a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/579f49ab2d438cef684cb4904e4ea1d03ddada33))
* **web:** review planning candidates ([17efe50](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/17efe50f040738b156b3edbe57c3032e0f6301b7))
* **web:** UI de RH, Kits, integracoes e gestao granular de clientes ([8a5fe94](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8a5fe9480146e340395471ddfa2656d3e5e60547))
* **wiki:** base de conhecimento interna com markdown e anexos ([21dfd02](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/21dfd024d5cdd2862b49fc49a707f6a520941e7b))
* **wiki:** importar manuais core do monorepo com um clique ([1b6e85c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1b6e85c17a401bbd671182818e1b70dad22b71e7))
* **workspace:** granularizar controle de modulos por cliente (CRM, Financeiro, Estudio IA, Metricas, Integrações) e ocultar secao de vagas do workspace de clientes ([34a0cbe](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/34a0cbeff8bb346966cde44938dd4f009280a0e5))


### Bug Fixes

* **admin:** resolve backend crash on reload and auth headers for legacy endpoints ([b2e6b2a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b2e6b2a0bdada0de1b0eea5bad41b3ab81ea4efe))
* **admin:** resolve IdeaBank buttons, Office scaling, restore Engineering documents & Topbar mock ([90d4296](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/90d429696716588cff32eb7a0d5285175372e8ae))
* **admin:** resolve PROJECT_ROOT crash properly and apply credentials to all legacy fetches ([5be0fab](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5be0fab1b7b97bcc9502e8f4ebf69796df415f34))
* **api:** fix create_artifact def in client_hub router and move delete client to Gerenciar Cliente drawer ([6162f6d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6162f6d1f6f8a90831b7e5e036f5e8fba09cd5fd))
* **api:** resiliencia no import de worker com worker_bridge ([369d0e4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/369d0e4ada96019946d8db4a80733f9f43225326))
* **auditoria:** plugar calendario editorial e entregas do portal, arquivar cliente, atribuicao roteiro-post e remover hook duplicado ([1cc9f43](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1cc9f43632278060fa73260f31c499ce4c708bf6))
* **auth:** remover e-mail padrao fixo do login e adicionar alternador de visibilidade de senha com icone de olho ([6f19009](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6f19009db080339ecc3d903273c7814c68a36e41))
* **bioma-web:** complete backoffice route migration ([850c0a3](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/850c0a393df8f00b26ca5a6ab70088b8d2335d00))
* **bioma-web:** hide profile hero when not in user tab ([d00ff59](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d00ff59a78fd7d9b1c736e7c5864616cb594e7a2))
* **bioma-web:** honest demo labeling and real-data editorial calendar ([a249ab5](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a249ab5c81f54fcb6f9cf22587c7fd6efd941342))
* **bioma:** allow local cors and stabilize layout ([4d3502d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/4d3502d936505cfe96f68e118d11f41eeebdac81))
* **bioma:** blindar backoffice EG do Gemini e honestidade no login ([fd8cfcf](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/fd8cfcfa34da9c99bdf1bc0172f3235d6f1762d8))
* **bioma:** clear stale session alerts ([05800e8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/05800e84db66e8d4fad26b5762e128d4322af4dd))
* **bioma:** destravar boot da API e build do web (P0 da reauditoria) ([434ebb3](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/434ebb312f6537f724ec4f26e5bc24675200ac11))
* **bioma:** fechar os vazamentos que enchiam a carteira e a central de propostas de lixo de teste ([9e979ba](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/9e979ba85ca816d8dfaba1521ecaf394ac860d07))
* **clickup:** make projections tenant scoped ([5ae7156](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5ae71563484aec6ccec643be1edb8896c2bf4bfa))
* **integrations:** resolve clickup dropdown and label custom fields to human text ([1fd45ad](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1fd45adc3937cf75c37177b1d0ae0a8c2052d1e5))
* **kits,radar,workspaces:** adicionar fotos em pecas de kit, modal de montagem de kit, varredura de radar customizavel e remover tag pendente da Operacao EG ([f0ae0cf](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f0ae0cf26f86fe356237116f6dc8e445abb0caa0))
* **kits:** utilizar api.workspaces() para listar clientes na entrega de kits ([309bc10](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/309bc103635903354d9d2c974d1a3551d484e560))
* **login:** corrigir responsividade, orfa no aviso de privacidade e estados ausentes ([1cc5852](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1cc5852c6047a10527f52c2e53bd8f365c467a52))
* **mcp,cockpit:** corrige bugs do MCP, plugar BriefingPanel e implementar metricas reais do cockpit EG ([a8bb61b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a8bb61b1a06a06a3fee17d9da15721ae46b03b87))
* **office:** import legacy office assets into public directory for Phaser game ([dfccf8b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/dfccf8b34cbe8d905ca6c113372015de1a83586e))
* **proposals:** avaliação de vaga com IA não fabricar mais nota ([f08db9a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f08db9a3df3307a3c8cfb459020fcff55997901d))
* **proposals:** corrigir erro 500 ao importar worker_bridge e adicionar secao de plataformas na tela de integracoes ([2ac2f06](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/2ac2f06d3b9aa50a515695313fc08aeeebe4f381))
* **proposals:** corrigir erro 500 na geracao de proposta e adicionar aba de auditoria e otimizacao de perfil IA ([ab788d4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ab788d4e046d3a66c67aaf7115704e0c44f54dc0))
* **proposals:** corrigir propriedade de estilo no ProposalsManager ([c4234e5](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c4234e5aa8aa32f599c9625a560588f4f0c8e215))
* **proposals:** remove simulated commercial outcomes ([68c9bdb](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/68c9bdb77ce16991724ee2b8783933310d534ba4))
* **research:** keep prospecting intelligence internal ([a5ae3b7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a5ae3b76ec69343884d8883c25a99fe73673be8d))
* **ui:** corrige desalinhamentos e bugs da tela de clientes ([81e0391](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/81e0391ad1d0a10e7af4c571c026cedc1f5b9f21))
* **ui:** corrige erro de compilacao de TS no roteamento de detalhes ([af2767d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/af2767d5b06227fa9850d0cfd031bfee8f83cb68))
* **ui:** remove clickup_task_id property form ArtifactPayload creation payload that caused TS build error ([4db2baa](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/4db2baab6b63e40038e0164cd7f98a6394652648))
* **ui:** remove emoji da badge admin, corrige duplicidade e corrige validacao de admin no hub ([b5e6ca6](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b5e6ca6a90a51ab7c953722897ab898c98bfaade))
* **ui:** renomear modulo para Freelas e Propostas, remover emoji de raio, ajustar contraste de cores das droplists e remover aba planejamento ([406a1dc](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/406a1dc2f25d08f905d640b6a70e338798137c12))
* **versao:** sidebar mostra branch e commit do build em vez de fingir release parado em 0.1.0 ([7a8c56e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7a8c56e2f230f3867186649e75bdb0cb02aa5790))
* **versao:** sidebar mostra so a versao; build info sai da interface e vai para window.__BIOMA_BUILD__ ([6864458](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6864458b4a1d55015949b8478715a561eef6b22c))
* **web:** corrigir discrepancia de ID de rota eg-propostas no menu e navegacao ([0075b9c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0075b9c30d99200e45c21806f4e3fbd8aecab6b3))
* **web:** corrigir scroll duplo, padronizar tags de integração e adicionar logos das ferramentas ([e031c29](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e031c2973204f9d9282590ebd72abd272b8ef249))
* **web:** corrigir tipos e propriedades do gerenciador de kits ([7706814](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7706814ad0b9d0732e7817da5327c06b7cf3512e))
* **web:** enforce safe task and client actions ([ee0fd5e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ee0fd5eb239b76a8db4482c2e29f8c158ad13187))
* **web:** exibicao dinamica dos modulos de backoffice no menu lateral ([5504182](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/55041828fa71f5fbf4c8ad90f738eea899f91dcb))
* **web:** redesenho visual de RH e Kits com design system nativo e rota admin ([19c51f4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/19c51f45f8dab9fb8c7d6ef483691242be8c0f7d))
* **web:** remover definicoes duplicadas de tipos de kits em api.ts ([aeb05b8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/aeb05b8f469d0f65000a0a479e53b20957a30d98))
* **web:** remover identidade e voltar duplicados no workspace da agência ([8f01ea2](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8f01ea2f1f192ba9313b14b45637363357c9de5f))
* **web:** restaurar declaracao de apiOnline em App.tsx ([2a98bd7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/2a98bd7a284004d1503674f2ea55fc6554b25fe9))
* **web:** restore editingProvider state in IntegrationsTab ([7c36c0f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7c36c0fcab991b845406351999a767d875292e2d))
* **wizard:** corrigir CSS do titulo do modal e integrar acionamento do Squad IA de Onboarding ([bd97b4e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/bd97b4ebe96ad4397f777ad07b6017183e0ffaf8))
* **wizard:** remover Henrique de responsaveis EG, eliminar duplicacao de Conteudo, uniformizar cores e explicar onboarding kickoff ([48ef6af](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/48ef6af0014d73dcf3903b98a13dc10a1695eaad))


### Performance Improvements

* **web:** definir cache padrao do React Query ([a715823](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a715823c24b3980804a459b09449acc69888833b))

## [0.2.0](https://github.com/EverGreen-Agency/evergreen-ai-os/compare/bioma-web-v0.1.0...bioma-web-v0.2.0) (2026-07-31)


### Features

* **admin:** renomear rotas legadas e adicionar endpoints para edição de documentos ([d2945c8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d2945c898e049c87f2f1de17b30e3abad7b0085a))
* **analytics,whatsapp,pdf:** consolidar integracao real de midia, disparos WhatsApp e exportacao de relatorios PDF ([acedb0b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/acedb0b4eedc38cfe61d12bbbd9f42ba8466bfb0))
* **api:** add commercial lifecycle and sales copilot ([3cc9a35](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3cc9a3596fa1a4bec3267e5681bb15648722fc95))
* **api:** add structured proposal briefs ([06e183f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/06e183fd36874bca8f5226a9d9c66aaf74675358))
* **api:** create legacy endpoints for architecture and phaser office, integrating UI ([33b1f4d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/33b1f4d3baf41e6d6865593178a6800a4c5e541e))
* **api:** create legacy endpoints for tech radar and idea bank ([c0f7ca9](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c0f7ca9a7c09ca23c8a527f7d924bf6b64816fba))
* **auth:** implementar opcao Lembrar Deste Dispositivo com sessao de 30 dias ([cdcf380](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cdcf380638fd3adad91ce11a00f39930c5fd8422))
* **auth:** implementar pre-hydration instantanea, rolling sessions e gerenciador de dispositivos ativos ([31c946b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/31c946b9756d5de1326afa0db7cebf00daa622f9))
* **auth:** implementar tokens de acesso pessoal (PAT) para apps externos ([ede2b79](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ede2b79ec74949a4edba96deae9265a3c3f1967a))
* **bioma-web:** add portfolio navigation views ([a4ac5e1](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a4ac5e1f07ff048f8c3832ed6b6f39bb2fb32075))
* **bioma-web:** apply brand asset structure and favicon ([90e793e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/90e793e84565c05817128815e4e9b8963e8e0f26))
* **bioma-web:** enforce client hub boundary ([aa0a020](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/aa0a0201c265531c909e3be8b6f637416e3081c3))
* **bioma-web:** improve avatar cropper ui with styling and zoom slider ([ba8713e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ba8713e7a5dd29be646b79eeb9d3c604831a065c))
* **bioma-web:** moss dark theme with EG design tokens ([92a698f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/92a698ff34dd9d36dc1d6306b42d5158f7053033))
* **bioma-web:** recharts trend chart in analytics demo ([c9707e4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c9707e48cd6a57730d3420e8209d13a39536991e))
* **bioma-web:** restore EG workspace navigation ([f66cd67](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f66cd67ee0f5fbea9aba9b11e54d99eafa506983))
* **bioma-web:** split views and add HM-inspired experiences (antigravity baseline) ([c52349e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c52349e8ca615fdcea5f66ae8bce3e95ef6e9c69))
* **bioma-web:** structured briefing and brand book from real artifact content ([0d208b0](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0d208b0e67c55cdfc5eccac31abcca35f563dc0d))
* **bioma-web:** update settings visual structure, avatar crop and sidebar integration ([fbd8337](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/fbd8337b0c94e3c7ad028410a9c84c88ce178503))
* **bioma:** aba Integracoes 100% real (fim dos mocks) ([12385ca](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/12385cacb0c91f347755898d53ca4772c85afcda))
* **bioma:** add AI content studio ([85bb410](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/85bb410d67049e29588e7c03b2a2f3015f791649))
* **bioma:** add approval workflow ([52b6ce6](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/52b6ce6ab14b622dfcf3df4994b9ce1a8932c5ba))
* **bioma:** add clickup sync bridge ([3fd90ef](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3fd90ef565057fbefa09cb38ec97ccbcd8c6b1d5))
* **bioma:** add client hub data flow ([8ac57e8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8ac57e88dbbd0a32c860c17810048422c35c6d10))
* **bioma:** add editable mvp operations ([5439f46](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5439f4668a35d40362cb9bb9a0b43ea6c63af036))
* **bioma:** add multi-provider AI control plane ([d57976e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d57976e7fa49c13d6ae377562c34972502b3c207))
* **bioma:** add workspace API adapters ([e0bb519](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e0bb519a385fe2dd2011cb3aeac5a776f8fda975))
* **bioma:** add workspace teams and authorization ([a007d46](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a007d46ea5775761434258e30383767394a533f0))
* **bioma:** certificações (MOD-CERTIFICACOES-001) + ADR Autentique (MOD-CONTRATOS-001) ([c244e82](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c244e823c2333647009caee914b0f1335fca9676))
* **bioma:** connect commercial views and railway deploy ([15af53f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/15af53f29efc9d376e41e4460c297241e1ee6203))
* **bioma:** convite de usuario cliente (AUTH-001) e feature-gating por organizacao ([e810352](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e8103527307f74e19c36bffe2f4518beb1a2574d))
* **bioma:** Google como vinculo deslinkavel (AUTH-003) e limpeza LGPD ([0e810e7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0e810e7f03248c7c9abd37cf9dbba85bbad259b5))
* **bioma:** migrate performance workspace context ([a11e018](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a11e018fe186b178a5b22b05a3e7466c2959b382))
* **bioma:** módulo de logística de kits (MOD-LOGISTICA-KITS-001) ([70cff93](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/70cff938e343fee724999e466aa31eaf805e87b4))
* **bioma:** módulo de RH — rampagem, satisfação e carteira de gestor (MOD-RH-001) ([7e74819](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7e74819a8168cab5164cc5ab40cd66312b852663))
* **bioma:** performance deep pages, bundle splitting, and file storage ([058fc42](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/058fc42ad59a6bb36f4b8fb79cc1efa7819e38f6))
* **bioma:** persist authorized workspaces ([a459428](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a459428472e0009a08ecc64aa28b20d5b691ec8f))
* **bioma:** prepare staging deployment ([5132707](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5132707d964e670f30071162f8104ef22fe5c96a))
* **bioma:** Raio-X comercial, IA multimodal, Ads sociais, WhatsApp, squads autônomos, brand book, calendário editorial e MCP ([5c6117e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5c6117e8f7bb749c67c24d3b7940726304008a62))
* **bioma:** recuperacao e rotacao segura de senha (AUTH-002) ([0453dfb](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0453dfb43a4394fd8dd44788556e38a5f716d556))
* **bioma:** remove clickup_task_id/clickup_folder_id do schema ([180bdb2](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/180bdb2c7c90fcd062488d2ecd85c3b9d5c2730f))
* **bioma:** retire ClickUp adapter (INT-CU-RETIRE-001) ([9f79bec](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/9f79bec9f5123547a8ff5560772749d3c83854d8))
* **bioma:** scaffold mvp app ([8587eec](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8587eec43691e264628665320eccfa9f851e90db))
* **bioma:** sync real de Meta Ads e LinkedIn Ads (MOD-BI-SOCIAL-001) ([be7531d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/be7531df167d1dd4374bc6569e50b6af295f8b0f))
* **briefing:** rascunho gerado a partir dos sinais reais do cliente, com fontes usadas e ausentes explicitas ([0899538](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0899538b1338fb5dcd494f0f6b1dbb54162232df))
* **clients:** add delete client functionality and fix settings view scroll ([4f4d715](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/4f4d7158c790e0176471ef6a9152d65cfdffe53c))
* **clients:** adicionar status Projeto Concluido para sprints pontuais e flexibilizar entregas iniciais adaptativas ([a87f2cd](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a87f2cdd26e1b0eacc086173f5dbda6c912998df))
* **clients:** responsividade do grid, aba Score com Raio-X EG completo e melhora de espacamentos ([2b4d9c0](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/2b4d9c067c78406e4499c3d76410108997a22d64))
* **clients:** wizard de novo cliente com módulos e onboarding ([8d4fb52](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8d4fb5251876d26f998c628499d6fb474cd60f21))
* **cockpit:** integracoes sem sincronizar e prospects aguardando aprovacao entram no painel de acao ([9cc363d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/9cc363defc576c3b71a16f98f6e8c302695a0c1b))
* **cockpit:** meta de leads e verba do mes por cliente, com percentual atingido no rollup da carteira ([88a4f47](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/88a4f47741903c67b649206bc40ec2db6de17aa0))
* **cockpit:** rollup executivo de performance da carteira (investimento por canal + leads por cliente) ([45cdaa5](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/45cdaa5f196c3671029d76aa2fbb35c85ec09231))
* **cockpit:** tornar o painel do admin EG acionavel e corrigir contagens ([50e7b73](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/50e7b73986a964ab29fe5b96bec44aa20f07a755))
* **content-ai:** retrospectiva de conteudo, banco de ganchos e geracao de roteiros sem briefing ([0ea2113](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0ea21139c85669caf6951f6dc72238dc80c0dec5))
* **contracts:** gerar contrato tipado a partir do OpenAPI ([24293fa](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/24293fa6e074c4c94e1b0185e67fa2c60a692823))
* **copilot:** destacar Copiloto de Vendas em menu proprio e refatorar UI de inputs e botoes ([1a22edf](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1a22edf7400928f4ddb1ae2be35f5e573f2bcce7))
* **copiloto-vendas:** importar transcricao real do Fathom para a sessao, idempotente e exigindo consentimento ([df11b7c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/df11b7cba330fdcc99d8e15c2cc6853e4bd911cb))
* **copiloto:** comando / dentro do chat da tarefa, com acoes aplicadas e fontes citadas ([33f1574](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/33f1574a87c16e07c71b3c930e7a1c8c259a1e7f))
* **estudio:** placar de aprendizado comparando roteiros da IA com o resto da conta ([b2402f8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b2402f817db12f9a2ae8592fd00855f58bd286ca))
* **github:** escrita idempotente de issues com confirmação HITL (PROJECT-GH-002) ([56a928f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/56a928f22697c8602f0a9c14cee8dd44b8aed641))
* **github:** project tech activity read-only ([57e5c9a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/57e5c9ad861a3c0ffb46a85f5751c0d3e4f37c87))
* **integrations:** conectar Google Meu Negocio, Google AdSense e YouTube organico ([3a31a37](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3a31a37352df4f7953f56da794911cf221f515e8))
* **integrations:** conectar TikTok organico, TikTok Ads e LinkedIn organico via OAuth ([539fa69](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/539fa69a450087d48ee0babc77d90f6454363f9e))
* **integrations:** finalizar integracao real de midias Meta/Linkedin, automacao WhatsApp multiprovider e relatorios executivos PDF em Analytics e Propostas ([1dd0946](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1dd094673b5fc2d3a8493858636b2c275b70e934))
* **integrations:** guias de conexao por integracao, RD Station CRM, HubSpot e correcao do card multi-conta ([d8ea324](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d8ea324423e403ffeadb4ba5b19031e024a6f5b5))
* **integrations:** implementar varredura de midia real Meta e Linkedin, automacao WhatsApp e exportador de relatorios executivos em PDF ([af27bb7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/af27bb788d5f2169c88b79a2b0d695ab168677bb))
* **integrations:** import all clickup spaces and templates, add sync toggle switch ([5b6ffdc](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5b6ffdcc002f9ca6dfbf31a6223b5ed2e4dd9695))
* **integrations:** padronizar badges, configurador interativo de plataformas de freela e integracao financeira de gastos ([3a3f767](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3a3f7676b33b4672e97a67f8be0ef04e2aa6fbbd))
* **memoria:** telas de memoria global (Operacoes de IA) e por cliente (Contexto), fila de revisao de skills ([a8e6f5f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a8e6f5fd4d051dedc5b123609c1cbe4dd8c646a9))
* **navigation:** mover Planejamentos para menu proprio e reposicionar seletor por pagina ao lado de proxima pagina ([82edf93](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/82edf9339d4c9784a6e2015a6e7aead88e68c12c))
* **onboarding:** execute assisted setup squad ([fd9b26d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/fd9b26d2b08445716a04cef4b2491763979e426c))
* **planning:** add versioned strategic intake ([3b67673](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3b6767344e79eca8e4492330f9e0983211152a0e))
* **projects:** add candidate backlog approval ([81538e3](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/81538e39d93655294978e565434b66389f3c3d41))
* **projects:** add native contract scope engine ([da3e083](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/da3e08331bdb9a663c6f41acf8a6686ef35ad74b))
* **projects:** add technical planning context ([3762181](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/37621810ab184b86ffe8c977242c719f09800a7b))
* **projects:** track technical delivery phases ([6cb2e05](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6cb2e05abfb503d2fead58f986c4c6eefe91a220))
* **proposals:** adicionar painel de Big Data e Inteligencia de Conversao de propostas ([af524a8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/af524a89a8cd1135f1f51e145ce7ba8b02b1d928))
* **proposals:** adicionar varredura manual instantanea de oportunidades com antiduplicidade ([e54c992](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e54c992be537133553bf3143fd66f0edcb20e1a2))
* **proposals:** implementar avaliacao contextual de vagas com IA baseada no banco de competencias e squads ([cdefc1f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cdefc1f599ea8c4e7490079ca4318b670a597f0f))
* **proposals:** implementar engine de auto-vigilancia e auditoria automatica de perfil por URL ([8552540](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8552540a5a3ab016badcc20c7194d023430bad55))
* **proposals:** implementar injecao automatica de cases e inventario de gaps tecnologicos ([6f4a614](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6f4a614f75cc0cd0bf0f8d9afe2819c5560c790b))
* **proposals:** implementar motor financeiro de ROI, CAC e custo por proposta por plataforma ([307f86c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/307f86c26bbd02ad2662c87ad196d19874023744))
* **proposals:** radar de oportunidades automatico e gerador de propostas comercial com IA ([680a322](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/680a3221ed2a6e4e305f960ef7b362dca73cab00))
* **radar-local:** import de planilha sem custo de API, sinais de rescan por place_id e abordagem calibrada pela pesquisa de mercado do nicho ([e3a1ffd](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e3a1ffd302f392ebf8b726c28f9ca71ec9586a2e))
* **radar-local:** prospeccao de negocios locais via Google Places com auditoria de presenca e aprovacao humana obrigatoria antes do outbound ([14b3a0a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/14b3a0a25bb1210d252658df90e4a769f96b44b4))
* **radar:** adicionar busca, filtros de plataforma e score, paginacao e reorganizar botoes no radar de vagas ([a4c8082](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a4c8082f698e3dd731aac31d9f9a0d52f4f1694b))
* **settings:** adiciona upload de foto de avatar, novos campos de perfil e renomeia aba de integracoes ([6589147](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6589147383ed90aa64449d4e41189ac11127794a))
* **tarefas:** operacao interna da EG, responsavel, projeto e subtarefa na UI ([1cf5fff](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1cf5fff1238560eb4b7959da8353e82d1aa17b70))
* **tarefas:** projeto e subtarefa na API, comentarios, criar tarefa em todas as visoes ([30371d4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/30371d47667ad1a746f0a110f1cbad501cccd9c7))
* **tarefas:** visao Gantt para qualquer frente, filtros rapidos e data de inicio ([b995e07](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b995e07792dd03152de89d1f3186edc170ffc036))
* **tasks:** add calendar view, subtasks, recurrence, and task dependencies ([e29295f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e29295f28c29737866dd22efac000cb4890c1b7b))
* **tasks:** implement clickup-like task management and custom fields ([97982ef](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/97982ef3715bc061a6cabe5a4da13eae2a06926c))
* **teams:** version portfolio manager ([7d0bc3a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7d0bc3a8770590a534d99452c42effceefff117f))
* **tech:** publish github activity to client hub ([188a45b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/188a45b9a9e5bfb078dd101b6db547f3746e8148))
* **ui:** adicionar formulário de nova ideia no topo do banco de ideias ([1998f50](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1998f508e3c43a747eab1ea71a0fc9a51f02325a))
* **ui:** create Integrations tab with MCP-like cards ([997cb93](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/997cb93649cbb877d4f23ec397f1d934e6af033d))
* **ui:** cria rota e pagina dedicada para ClientHubView e corrige auto-select de clientes ([f065e40](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f065e40f98d7026563abe15eded2be970e01a8b6))
* **ui:** implementar modo de edição para specs de engenharia e ideias ([7a1d44e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7a1d44e6a4ce96e48ef8cc02c7fed6edeb9d4f3c))
* **ui:** nest integrations under company profile tab ([78c2b25](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/78c2b254ce7720ccfbfefe2e54764280621fc061))
* **ui:** redesign settings and CRM modules, remove legacy clients ([57b1d47](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/57b1d47cbd44a85d999bc45be85c02ff50e1d365))
* **ui:** refatoracao do admin dock, drawer e botoes e correcao css do score ([1dafef6](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1dafef65ca2e078cfb1b2059fc694308fa3d6882))
* **vault:** add encrypted client access vault ([ad9d679](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ad9d6791eda14500a2b2e40ed306d3f65f827db6))
* **vault:** cover operational access fields ([49f7a41](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/49f7a4114c622a9a7e20beceb021135b048da0fd))
* **vault:** expose company access vault ([e868906](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e868906d0f5a287145fd23c6c41554927d5d18df))
* **web:** add AI operations and finops dashboards ([58855bf](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/58855bf51b000982b378c8c6f55cf2ad0cf1d429))
* **web:** add client context onboarding ([c721f48](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c721f4837d156e9cfa9af23a03afae6e3e36b726))
* **web:** add commercial proposal wizard ([3a9a011](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/3a9a011b31639ae527765c8601d865a6783f7d84))
* **web:** add live meeting copilot workspace ([cd023a7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cd023a702e73372a6cda0cb0e621c60b48e8fcc9))
* **web:** add market research studio ([a6b573d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a6b573d566e2fffb0ad75ddbaedfac4422e075c5))
* **web:** add proposal lifecycle and copilot workspace ([4300e49](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/4300e496fee3c9fd872049b950e7dcf2afc61367))
* **web:** configure react-router, zustand, react-query and vite proxy port ([a977fad](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a977fad9e5f74e537872fce5b96131faf92bd0b6))
* **web:** connect client wizard to project plans ([794154e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/794154ebbfe47e3228083b2764bfbc6172162ad2))
* **web:** enhance engineering module UI with markdown rendering and tabbed layout ([b16ba59](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b16ba59554b1aab60690346aea8033438b89f88f))
* **web:** guide tech project planning ([cc162c9](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/cc162c9988a67828c5fcf27eb7b6e6afb83a17a2))
* **web:** replace ContentView with WikiEgView to establish EG wiki ([579f49a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/579f49ab2d438cef684cb4904e4ea1d03ddada33))
* **web:** review planning candidates ([17efe50](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/17efe50f040738b156b3edbe57c3032e0f6301b7))
* **web:** UI de RH, Kits, integracoes e gestao granular de clientes ([8a5fe94](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8a5fe9480146e340395471ddfa2656d3e5e60547))
* **wiki:** base de conhecimento interna com markdown e anexos ([21dfd02](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/21dfd024d5cdd2862b49fc49a707f6a520941e7b))
* **wiki:** importar manuais core do monorepo com um clique ([1b6e85c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1b6e85c17a401bbd671182818e1b70dad22b71e7))
* **workspace:** granularizar controle de modulos por cliente (CRM, Financeiro, Estudio IA, Metricas, Integrações) e ocultar secao de vagas do workspace de clientes ([34a0cbe](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/34a0cbeff8bb346966cde44938dd4f009280a0e5))


### Bug Fixes

* **admin:** resolve backend crash on reload and auth headers for legacy endpoints ([b2e6b2a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b2e6b2a0bdada0de1b0eea5bad41b3ab81ea4efe))
* **admin:** resolve IdeaBank buttons, Office scaling, restore Engineering documents & Topbar mock ([90d4296](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/90d429696716588cff32eb7a0d5285175372e8ae))
* **admin:** resolve PROJECT_ROOT crash properly and apply credentials to all legacy fetches ([5be0fab](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5be0fab1b7b97bcc9502e8f4ebf69796df415f34))
* **api:** fix create_artifact def in client_hub router and move delete client to Gerenciar Cliente drawer ([6162f6d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6162f6d1f6f8a90831b7e5e036f5e8fba09cd5fd))
* **api:** resiliencia no import de worker com worker_bridge ([369d0e4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/369d0e4ada96019946d8db4a80733f9f43225326))
* **auditoria:** plugar calendario editorial e entregas do portal, arquivar cliente, atribuicao roteiro-post e remover hook duplicado ([1cc9f43](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1cc9f43632278060fa73260f31c499ce4c708bf6))
* **auth:** remover e-mail padrao fixo do login e adicionar alternador de visibilidade de senha com icone de olho ([6f19009](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/6f19009db080339ecc3d903273c7814c68a36e41))
* **bioma-web:** complete backoffice route migration ([850c0a3](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/850c0a393df8f00b26ca5a6ab70088b8d2335d00))
* **bioma-web:** hide profile hero when not in user tab ([d00ff59](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/d00ff59a78fd7d9b1c736e7c5864616cb594e7a2))
* **bioma-web:** honest demo labeling and real-data editorial calendar ([a249ab5](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a249ab5c81f54fcb6f9cf22587c7fd6efd941342))
* **bioma:** allow local cors and stabilize layout ([4d3502d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/4d3502d936505cfe96f68e118d11f41eeebdac81))
* **bioma:** blindar backoffice EG do Gemini e honestidade no login ([fd8cfcf](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/fd8cfcfa34da9c99bdf1bc0172f3235d6f1762d8))
* **bioma:** clear stale session alerts ([05800e8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/05800e84db66e8d4fad26b5762e128d4322af4dd))
* **bioma:** destravar boot da API e build do web (P0 da reauditoria) ([434ebb3](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/434ebb312f6537f724ec4f26e5bc24675200ac11))
* **clickup:** make projections tenant scoped ([5ae7156](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/5ae71563484aec6ccec643be1edb8896c2bf4bfa))
* **integrations:** resolve clickup dropdown and label custom fields to human text ([1fd45ad](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1fd45adc3937cf75c37177b1d0ae0a8c2052d1e5))
* **kits,radar,workspaces:** adicionar fotos em pecas de kit, modal de montagem de kit, varredura de radar customizavel e remover tag pendente da Operacao EG ([f0ae0cf](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f0ae0cf26f86fe356237116f6dc8e445abb0caa0))
* **kits:** utilizar api.workspaces() para listar clientes na entrega de kits ([309bc10](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/309bc103635903354d9d2c974d1a3551d484e560))
* **login:** corrigir responsividade, orfa no aviso de privacidade e estados ausentes ([1cc5852](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/1cc5852c6047a10527f52c2e53bd8f365c467a52))
* **mcp,cockpit:** corrige bugs do MCP, plugar BriefingPanel e implementar metricas reais do cockpit EG ([a8bb61b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a8bb61b1a06a06a3fee17d9da15721ae46b03b87))
* **office:** import legacy office assets into public directory for Phaser game ([dfccf8b](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/dfccf8b34cbe8d905ca6c113372015de1a83586e))
* **proposals:** avaliação de vaga com IA não fabricar mais nota ([f08db9a](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/f08db9a3df3307a3c8cfb459020fcff55997901d))
* **proposals:** corrigir erro 500 ao importar worker_bridge e adicionar secao de plataformas na tela de integracoes ([2ac2f06](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/2ac2f06d3b9aa50a515695313fc08aeeebe4f381))
* **proposals:** corrigir erro 500 na geracao de proposta e adicionar aba de auditoria e otimizacao de perfil IA ([ab788d4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ab788d4e046d3a66c67aaf7115704e0c44f54dc0))
* **proposals:** corrigir propriedade de estilo no ProposalsManager ([c4234e5](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/c4234e5aa8aa32f599c9625a560588f4f0c8e215))
* **proposals:** remove simulated commercial outcomes ([68c9bdb](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/68c9bdb77ce16991724ee2b8783933310d534ba4))
* **research:** keep prospecting intelligence internal ([a5ae3b7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a5ae3b76ec69343884d8883c25a99fe73673be8d))
* **ui:** corrige desalinhamentos e bugs da tela de clientes ([81e0391](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/81e0391ad1d0a10e7af4c571c026cedc1f5b9f21))
* **ui:** corrige erro de compilacao de TS no roteamento de detalhes ([af2767d](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/af2767d5b06227fa9850d0cfd031bfee8f83cb68))
* **ui:** remove clickup_task_id property form ArtifactPayload creation payload that caused TS build error ([4db2baa](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/4db2baab6b63e40038e0164cd7f98a6394652648))
* **ui:** remove emoji da badge admin, corrige duplicidade e corrige validacao de admin no hub ([b5e6ca6](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/b5e6ca6a90a51ab7c953722897ab898c98bfaade))
* **ui:** renomear modulo para Freelas e Propostas, remover emoji de raio, ajustar contraste de cores das droplists e remover aba planejamento ([406a1dc](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/406a1dc2f25d08f905d640b6a70e338798137c12))
* **versao:** sidebar mostra branch e commit do build em vez de fingir release parado em 0.1.0 ([7a8c56e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7a8c56e2f230f3867186649e75bdb0cb02aa5790))
* **web:** corrigir discrepancia de ID de rota eg-propostas no menu e navegacao ([0075b9c](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/0075b9c30d99200e45c21806f4e3fbd8aecab6b3))
* **web:** corrigir scroll duplo, padronizar tags de integração e adicionar logos das ferramentas ([e031c29](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/e031c2973204f9d9282590ebd72abd272b8ef249))
* **web:** corrigir tipos e propriedades do gerenciador de kits ([7706814](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7706814ad0b9d0732e7817da5327c06b7cf3512e))
* **web:** enforce safe task and client actions ([ee0fd5e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/ee0fd5eb239b76a8db4482c2e29f8c158ad13187))
* **web:** exibicao dinamica dos modulos de backoffice no menu lateral ([5504182](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/55041828fa71f5fbf4c8ad90f738eea899f91dcb))
* **web:** redesenho visual de RH e Kits com design system nativo e rota admin ([19c51f4](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/19c51f45f8dab9fb8c7d6ef483691242be8c0f7d))
* **web:** remover definicoes duplicadas de tipos de kits em api.ts ([aeb05b8](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/aeb05b8f469d0f65000a0a479e53b20957a30d98))
* **web:** remover identidade e voltar duplicados no workspace da agência ([8f01ea2](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/8f01ea2f1f192ba9313b14b45637363357c9de5f))
* **web:** restaurar declaracao de apiOnline em App.tsx ([2a98bd7](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/2a98bd7a284004d1503674f2ea55fc6554b25fe9))
* **web:** restore editingProvider state in IntegrationsTab ([7c36c0f](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/7c36c0fcab991b845406351999a767d875292e2d))
* **wizard:** corrigir CSS do titulo do modal e integrar acionamento do Squad IA de Onboarding ([bd97b4e](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/bd97b4ebe96ad4397f777ad07b6017183e0ffaf8))
* **wizard:** remover Henrique de responsaveis EG, eliminar duplicacao de Conteudo, uniformizar cores e explicar onboarding kickoff ([48ef6af](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/48ef6af0014d73dcf3903b98a13dc10a1695eaad))


### Performance Improvements

* **web:** definir cache padrao do React Query ([a715823](https://github.com/EverGreen-Agency/evergreen-ai-os/commit/a715823c24b3980804a459b09449acc69888833b))
