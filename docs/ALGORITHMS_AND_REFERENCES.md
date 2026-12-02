# Algorithms and references

Every scoring and decision rule in OmniGraph v1.0.0, with its parameters and the papers it comes from. Derivations and
the alternatives that were rejected are in the [RFC](RFC.md) (sections 8–13 and 16). Where v1.0.0 departs from the
RFC, the entry says so.

## Retrieval

**BM25** (FTS5; Robertson & Zaragoza, 2009). Field weights: canonical key 4, title 3, tags 2, text 1, split text 1.

$$\text{BM25}(q,d) = \sum_{t \in q} \text{idf}(t)\,\frac{f(t,d)\,(k_1+1)}{f(t,d) + k_1\left(1 - b + b\,\frac{|d|}{\text{avgdl}}\right)}, \quad k_1 = 1.2,\ b = 0.75$$

**Reciprocal rank fusion** (Cormack, Clarke & Büttcher, 2009). Combines the lexical and dense rankings without a common
score scale; a node takes the best rank of its chunks per channel.

$$\text{RRF}(d) = \sum_{c \in \{\text{lex},\,\text{vec}\}} \frac{w_c}{k + r_c(d)}, \qquad k = 60$$

**Dense retrieval** (Reimers & Gurevych, 2019): cosine similarity between normalised bi-encoder embeddings, exact scan.

**Cross-encoder reranking and Platt scaling** (Nogueira & Cho, 2019; Platt, 1999). The top 15 fused nodes (RFC: 25)
are scored on (query, best chunk); the logit z is calibrated and items below τ_rel are dropped:

$$p(\text{relevant}) = \sigma(a\,z + b), \qquad \sigma(x) = \frac{1}{1+e^{-x}}$$

Isotonic regression (Zadrozny & Elkan, 2002) is specified for ≥ 1,000 labels and not used in v1.0.0.

**Trust factor.** With LCB₀.₀₅ the 5th percentile of the item's Beta trust and ρ_active = 1, ρ_stale = 0.5:

$$T(d) = 0.6 + 0.4\,\text{LCB}_{0.05}(d)\cdot \rho_{\text{state}}(d)$$

**Maximal marginal relevance** (Carbonell & Goldstein, 1998) when packing the brief:

$$\text{MMR} = \arg\max_{d \in R \setminus P}\Big[\lambda\,S(d) - (1-\lambda)\max_{d' \in P}\ s_{\cos}(d, d')\Big], \qquad \lambda = 0.75$$

## Graph expansion and paths

**Edge weights** with in-degree damping, and transition probabilities:

$$w(e) = \frac{c_e \cdot w_{\text{intent}}(p,\text{dir})}{\log_2\!\big(1 + \deg_{\text{in}}(v)\big)}, \qquad P(u \to v) = \frac{w(e)}{\sum_{e' \in \text{out}(u)} w(e')}$$

**Bounded personalised PageRank by push** (Andersen, Chung & Lang, 2006; Haveliwala, 2002). Restart vector on the
seeds in proportion to their scores; estimate p = 0, residual r = s. While some node has r(u) > ε·deg_out(u) and fewer
than 500 pushes have run, move α·r(u) into p(u) and spread (1 − α)·r(u) over its out-edges by P(u → v). α = 0.2,
ε = 10⁻³. The work is bounded by O(1/(εα)) independently of graph size. Scores are normalised per query:

$$\hat{p}(v) = \frac{p(v)}{\max\big(p_{\min},\ \max_{w \notin \text{seeds}} p(w)\big)}, \qquad S(v) = \hat{p}(v)\cdot \max_{u \in \text{seeds}} S(u)\cdot T(v), \qquad p_{\min} = 10^{-3}$$

**Explanation paths** (Dijkstra, 1959): best-first search from the seeds with non-negative costs, so the reported path
is the strongest one:

$$\text{cost}(e) = -\log w(e) \ \ge\ 0$$

`omni_trace` returns the K shortest loopless paths (Yen, 1971). Expansion bounds: 5,000 loaded edges, 500 pushes,
40 expanded nodes (80 for `explore`), depth 3. Lineage: spreading activation (Crestani, 1997) and seed-then-propagate
retrieval over a knowledge graph (Gutiérrez et al., 2024).

**Empirical-Bayes shrinkage** of per-intent predicate weights (Efron & Morris, 1975):

$$w_{\text{eff}}(p,\text{dir}) = \frac{n_0\, w_0(p,\text{dir}) + \sum_{s=1}^{N} u_s(p,\text{dir})}{n_0 + N}, \qquad n_0 = 10$$

## Linking

**Doc ↔ code** (entity linking: Shen, Wang & Han, 2015). Deterministic anchors first, then dense candidates and a
cross-encoder score calibrated with a cosine term, written above τ_hi and queued for review between τ_lo and τ_hi:

$$p(\text{link}\mid s,c) = \sigma\big(a\,z(s,c) + c_{\cos}\,\cos(s,c) + b\big)$$

**Contracts by Fellegi–Sunter** (Fellegi & Sunter, 1969; Winkler, 1988; Dempster, Laird & Rubin, 1977). For a provider
mention p and a consumer mention c with feature levels γ:

$$L(p,c) = \log\frac{\pi}{1-\pi} + \sum_{i=1}^{k} \log\frac{m_i(\gamma_i)}{u_i(\gamma_i)}, \qquad P(M\mid\gamma) = \sigma\big(L(p,c)\big)$$

m and u are fitted by MAP-EM with Beta/Dirichlet priors from the labelled fixture. Topic and schema agreement are
correlated, so when the broker is unresolved their log-odds are damped:

$$L(p,c) = \log\frac{\pi}{1-\pi} + w_{\text{broker}} + \kappa\,\big(w_{\text{topic}} + w_{\text{schema}}\big) + \sum_{i \notin \{\text{broker, topic, schema}\}} w_i, \qquad \kappa = 0.85$$

Link at P(M | γ) ≥ 0.80; candidate between 0.40 and 0.80. Payload schemas use IDF-weighted consumer containment
(consumers read a subset of producer fields):

$$C_{\text{IDF}}(F_p, F_c) = \frac{\sum_{k \in F_p \cap F_c} \text{idf}(k)\,\mathbb{1}[\text{type-compatible}(k)]}{\sum_{k \in F_c} \text{idf}(k)}, \qquad \text{idf}(k) = \log\frac{N_{\text{schemas}}}{1 + n_k}$$

## Knowledge, trust and consolidation

**NLI classification** (Williams, Nangia & Bowman, 2018; He, Gao & Chen, 2023; Conneau et al., 2018 for the
multilingual profile). A draft and a candidate are compared in both directions; fitted thresholds: entailment 0.981,
contradiction 0.70, relatedness 0.68. Both directions entailed means equivalent (NOOP); one direction means
refinement (ENHANCE); contradiction means CONFLICT; the uncertain band means ADJUDICATE.

**MinHash LSH** (Broder, 1997; Leskovec, Rajaraman & Ullman, 2020) is specified in the RFC for near-exact blocking,
where a pair with Jaccard similarity s becomes a candidate with probability 1 − (1 − sʳ)ᵇ. v1.0.0 blocks with dense
similarity and shared anchors instead and does not use MinHash.

**Beta trust with forgetting** (Jøsang & Ismail, 2002). Evidence i has weight wᵢ and age Δtᵢ; the prior does not decay:

$$\alpha = \alpha_0 + \sum_i w_i\,\lambda^{\Delta t_i}\,\mathbb{1}[\text{positive}_i], \qquad \beta = \beta_0 + \sum_i w_i\,\lambda^{\Delta t_i}\,\mathbb{1}[\text{negative}_i], \qquad \lambda = 2^{-1/h}$$

$$\text{mean} = \frac{\alpha}{\alpha+\beta}, \qquad \text{LCB}_{0.05} = F^{-1}_{\text{Beta}(\alpha,\beta)}(0.05)$$

**Review-queue priority** (active learning: Settles, 2009), with H the binary entropy of the item's probability:

$$\text{priority}(x) = \log\big(1 + \text{uses}_{90d}(x)\big)\cdot H\big(p(x)\big)\cdot\big(1 + \mathbb{1}[\text{stale}(x)]\big)$$

**Consolidation** keeps its sources and gates every rewrite (model collapse: Shumailov et al., 2024).

## Evaluation

$$\text{DCG@}k = \sum_{i=1}^{k} \frac{2^{g_i} - 1}{\log_2(i + 1)}, \quad \text{nDCG@}k = \frac{\text{DCG@}k}{\text{IDCG@}k}, \quad \text{Recall@}k = \frac{|\text{Rel} \cap \text{Top}_k|}{|\text{Rel}|}, \quad \text{MRR} = \frac{1}{|Q|}\sum_{q} \frac{1}{\text{rank}_q}$$

(Järvelin & Kekäläinen, 2002; Manning, Raghavan & Schütze, 2008.) Calibration error (Guo et al., 2017):

$$\text{ECE} = \sum_{m=1}^{M} \frac{|B_m|}{n}\,\big|\,\text{acc}(B_m) - \text{conf}(B_m)\,\big|$$

Clustering quality with B³ precision and recall (Bagga & Baldwin, 1998). Comparisons between systems use a paired
bootstrap over tasks or queries (10,000 resamples, 95% lower bound; Efron & Tibshirani, 1993) and a Wilcoxon
signed-rank test on per-task differences.

## References (44 papers)

### Retrieval and ranking

- Robertson, S. & Zaragoza, H. (2009). The Probabilistic Relevance Framework: BM25 and Beyond. *Foundations and Trends in Information Retrieval*, 3(4), 333–389.
- Cormack, G. V., Clarke, C. L. A. & Büttcher, S. (2009). Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods. *SIGIR 2009*.
- Reimers, N. & Gurevych, I. (2019). Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks. *EMNLP 2019*.
- Nogueira, R. & Cho, K. (2019). Passage Re-ranking with BERT. arXiv:1901.04085.
- Carbonell, J. & Goldstein, J. (1998). The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries. *SIGIR 1998*.
- Lewis, P. et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. *NeurIPS 2020*.
- Manning, C. D., Raghavan, P. & Schütze, H. (2008). *Introduction to Information Retrieval*. Cambridge University Press.

### Embeddings and vector search

- Nussbaum, Z., Morris, J. X., Duderstadt, B. & Mulyar, A. (2024). Nomic Embed: Training a Reproducible Long Context Text Embedder. arXiv:2402.01613.
- Wang, L. et al. (2024). Multilingual E5 Text Embeddings: A Technical Report. arXiv:2402.05672.
- Kusupati, A. et al. (2022). Matryoshka Representation Learning. *NeurIPS 2022*.
- Malkov, Yu. A. & Yashunin, D. A. (2020). Efficient and Robust Approximate Nearest Neighbor Search Using Hierarchical Navigable Small World Graphs. *IEEE TPAMI*, 42(4), 824–836.
- Radovanović, M., Nanopoulos, A. & Ivanović, M. (2010). Hubs in Space: Popular Nearest Neighbors in High-Dimensional Data. *JMLR*, 11, 2487–2531.

### Calibration

- Platt, J. (1999). Probabilistic Outputs for Support Vector Machines and Comparisons to Regularized Likelihood Methods. In *Advances in Large Margin Classifiers*, MIT Press.
- Zadrozny, B. & Elkan, C. (2002). Transforming Classifier Scores into Accurate Multiclass Probability Estimates. *KDD 2002*.
- Guo, C., Pleiss, G., Sun, Y. & Weinberger, K. Q. (2017). On Calibration of Modern Neural Networks. *ICML 2017*.

### Linking and record linkage

- Fellegi, I. P. & Sunter, A. B. (1969). A Theory for Record Linkage. *Journal of the American Statistical Association*, 64(328), 1183–1210.
- Winkler, W. E. (1988). Using the EM Algorithm for Weight Computation in the Fellegi–Sunter Model of Record Linkage. *Proceedings of the Section on Survey Research Methods, American Statistical Association*.
- Dempster, A. P., Laird, N. M. & Rubin, D. B. (1977). Maximum Likelihood from Incomplete Data via the EM Algorithm. *JRSS Series B*, 39(1), 1–38.
- Shen, W., Wang, J. & Han, J. (2015). Entity Linking with a Knowledge Base: Issues, Techniques, and Solutions. *IEEE TKDE*, 27(2), 443–460.
- Aho, A. V. & Corasick, M. J. (1975). Efficient String Matching: An Aid to Bibliographic Search. *Communications of the ACM*, 18(6), 333–340.

### Deduplication and NLI

- Broder, A. Z. (1997). On the Resemblance and Containment of Documents. *Compression and Complexity of Sequences 1997*.
- Leskovec, J., Rajaraman, A. & Ullman, J. D. (2020). *Mining of Massive Datasets*, 3rd ed., ch. 3. Cambridge University Press.
- Williams, A., Nangia, N. & Bowman, S. R. (2018). A Broad-Coverage Challenge Corpus for Sentence Understanding through Inference. *NAACL 2018*.
- Conneau, A. et al. (2018). XNLI: Evaluating Cross-lingual Sentence Representations. *EMNLP 2018*.
- He, P., Gao, J. & Chen, W. (2023). DeBERTaV3: Improving DeBERTa using ELECTRA-Style Pre-Training with Gradient-Disentangled Embedding Sharing. *ICLR 2023*.
- Shumailov, I. et al. (2024). AI Models Collapse When Trained on Recursively Generated Data. *Nature*, 631, 755–759.

### Graph algorithms

- Dijkstra, E. W. (1959). A Note on Two Problems in Connexion with Graphs. *Numerische Mathematik*, 1, 269–271.
- Yen, J. Y. (1971). Finding the K Shortest Loopless Paths in a Network. *Management Science*, 17(11), 712–716.
- Crestani, F. (1997). Application of Spreading Activation Techniques in Information Retrieval. *Artificial Intelligence Review*, 11(6), 453–482.
- Haveliwala, T. H. (2002). Topic-Sensitive PageRank. *WWW 2002*.
- Andersen, R., Chung, F. & Lang, K. (2006). Local Graph Partitioning using PageRank Vectors. *FOCS 2006*.
- Traag, V. A., Waltman, L. & van Eck, N. J. (2019). From Louvain to Leiden: Guaranteeing Well-Connected Communities. *Scientific Reports*, 9, 5233.
- Edge, D. et al. (2024). From Local to Global: A Graph RAG Approach to Query-Focused Summarization. arXiv:2404.16130.
- Gutiérrez, B. J. et al. (2024). HippoRAG: Neurobiologically Inspired Long-Term Memory for Large Language Models. *NeurIPS 2024*.

### Trust, statistics and learning loops

- Jøsang, A. & Ismail, R. (2002). The Beta Reputation System. *15th Bled Electronic Commerce Conference*.
- Efron, B. & Morris, C. (1975). Data Analysis Using Stein's Estimator and Its Generalizations. *JASA*, 70(350), 311–319.
- Settles, B. (2009). *Active Learning Literature Survey*. Computer Sciences Technical Report 1648, University of Wisconsin–Madison.
- Efron, B. & Tibshirani, R. J. (1993). *An Introduction to the Bootstrap*. Chapman & Hall.
- Järvelin, K. & Kekäläinen, J. (2002). Cumulated Gain-Based Evaluation of IR Techniques. *ACM TOIS*, 20(4), 422–446.
- Bagga, A. & Baldwin, B. (1998). Algorithms for Scoring Coreference Chains. *LREC 1998 Workshop on Linguistic Coreference*.

### Incremental processing and provenance

- Gupta, A. & Mumick, I. S. (1995). Maintenance of Materialized Views: Problems, Techniques, and Applications. *IEEE Data Engineering Bulletin*, 18(2), 3–18.
- Wagner, T. A. & Graham, S. L. (1998). Efficient and Flexible Incremental Parsing. *ACM TOPLAS*, 20(5), 980–1013.
- Moreau, L. & Missier, P. (eds.) (2013). PROV-DM: The PROV Data Model. W3C Recommendation.
- He, P., Zhu, J., Zheng, Z. & Lyu, M. R. (2017). Drain: An Online Log Parsing Approach with Fixed Depth Tree. *ICWS 2017*.

### Specifications and software

- SQLite: FTS5, WAL mode, STRICT tables, online backup API, `sqlite3_set_authorizer` (sqlite.org).
- tree-sitter parser generator and grammars (tree-sitter.github.io).
- SCIP Code Intelligence Protocol (github.com/sourcegraph/scip).
- Model Context Protocol specification (modelcontextprotocol.io).
- ONNX Runtime (onnxruntime.ai).
- OpenAPI Specification 3.1 and AsyncAPI Specification 3.0.
- uv / uvx (docs.astral.sh/uv).
