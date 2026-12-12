# Task 395 - live migration report

Task `.ai/tasks/todo/395-migrate-live-state-and-reconcile-history.yaml`,
milestone `PWF-01`, objective `OBJ-001`.

- **Base revision:** `fc01ec465542f0f03345868d76b1b741e954ade4`
- **Transaction:** `20261212T075949Z-b636bef5`
- **Check before:** 0 fail, 134 warn
- **Check after:** 0 fail, 29 warn

This report is the durable record of one authorised state operation. It
classifies every `done/` record that contradicted its queue from git
evidence, retrofits the legacy research records from their own reports,
writes the derived objective membership, and reports - without rewriting -
every contradiction the repository cannot settle on its own. The
machine-readable block below is the rollback record.

```yaml
migration:
  task: '395'
  revision: fc01ec465542f0f03345868d76b1b741e954ade4
  transaction: 20261212T075949Z-b636bef5
  writes:
  - path: .ai/tasks/done/208-add-repeatable-dependency-and-image-scans_DONE.yaml
    before: 39a154dacca7cc3efb2bc14958058daa273b0f591cd424b87ee01445236bcd57
    after: 3e44e06463c84c374a1d39511082f1943b063374c3ceddc0253a2296e4daf5a3
  - path: .ai/tasks/done/209-configure-renovate-update-proposals_DONE.yaml
    before: b6f7f93ce24d75e13fd87dc9a9f0985c987ae8483750edaf49ff4c9e47b019e1
    after: 6cf165b2143e4f653058b8c4a1197a582679f76baa4da9f3944eb6e0f005a170
  - path: .ai/tasks/done/248-prepare-github-actions-pr-checks_DONE.yaml
    before: c6b8066ee7f0f33d7501e76820e1f874b1589ea98a9c6892d566582969f71676
    after: e98fd1a8431538d0007ca4a79f88869791dbbcee8d9f9462ad3687b460beef9d
  - path: .ai/tasks/done/251-add-read-only-dependency-maintenance-workflow_DONE.yaml
    before: ced8a29f6ff7848ee1025aea6ba343a71c05b4f04438b9ff9c20b03909bfb84b
    after: b2c8e2cfa3ed19c6975b90de85d45b3622f3ee49792f7292fc10a348eb98275d
  - path: .ai/tasks/done/253-verify-worktrunk-opencode-desktop-lifecycle_DONE.yaml
    before: bb976336ea29f4076521c401b75f897c0ce7911e780bfc5d80655fe9c72e87d6
    after: 15af5f98d3f908e74237d57713197e21d21467e0706c7a12608cbf10c5c1ded9
  - path: .ai/tasks/done/259-type-processing-failures-at-source_DONE.yaml
    before: 85cde1e41943fe0cca725ed0d3655373ff012a028bcf15af57fc1773f54e0ccb
    after: 3810a625f9b3172dca2cfc2b1a8b101bd92d3e0dbb7974eec0f07595c6b74c1e
  - path: .ai/tasks/done/260-map-typed-failures-at-boundaries_DONE.yaml
    before: 0f720ee1b3567eacfa3cb7d85ffebe49d99d167a03fa6c5384fd7b0db30b3532
    after: 634aeeb281c9dce6c15c61502931cf099e8f0f67fef815590d5c9d15cd244f0c
  - path: .ai/tasks/done/261-infer-yoy-entity-from-declared-groupby_DONE.yaml
    before: 9956f2637ebc11f279eeab34584f3022d505d910d94bcecfdc1b13e01d5e3e52
    after: b1a02ac4c8b5438fee3ba77e0efae74bae2caca35d003fb4f4128941fa178529
  - path: .ai/tasks/done/262-validate-graph-grain-before-persistence_DONE.yaml
    before: b319ff1dc61d8714a864b70e76bd409d4deaf4abdf1ae2e0a0438982d38f6c46
    after: 3ec52b6615069acd82a7814aeb7e71d71a73700f506d44511fb9b83b0c3140b7
  - path: .ai/tasks/done/263-rebuild-filter-vocabulary-unconditionally_DONE.yaml
    before: ab3b2e595157a589ab84939e50b6af8846a8b8ce595f8b72462f688e9e86a512
    after: ed58c380125f6dea18a343c16828cf64e8102618980b3c8b69499df2ed294aeb
  - path: .ai/tasks/done/264-guard-append-measure-key-contract_DONE.yaml
    before: 4b14013de6150e62f66bb946f9a5ad238bd0c33710997910231d761041fb1574
    after: ec9591977d7558b7d823ffe743f4f0a2f49ea413f0a8eadbbde9b9e7d3d896d7
  - path: .ai/tasks/done/265-unify-numeric-dimension-identity_DONE.yaml
    before: f20c65be57a304ab4ea9459774d180ea7b8b6c4d164f1b64f136ef23c5508adb
    after: 1e7edd7d906318bc7fabdb524d934c89d67c50819bb50b6e8be252c9b3ce5956
  - path: .ai/tasks/done/266-repair-legacy-numeric-dimension-data_DONE.yaml
    before: 228a888e8e25a25d194364336bc22070e878ce879cf56ab81cdbb5b3c444c648
    after: 4cbdf09c8d99d4843d4fb929f12564aaa07fe42f02839329f03ff4bf6366f580
  - path: .ai/tasks/done/267-derive-deterministic-legacy-job-identity_DONE.yaml
    before: 1c9f721e6d1d517b8a141f09abf93378e0cb9ffa48c32331915df567c6665171
    after: 585f64e979686d062026aaaebbb1106aae13838e06986a585c39359705efee3a
  - path: .ai/tasks/done/268-compensate-definite-legacy-acceptance-refusal_DONE.yaml
    before: 9b4e095b7c55e16b59cefb828a76ed37228ebb80fc71396783975b01fb6fffbd
    after: 7e1360c6336e90da39c918a4143e0dd4c61d691eec509ca43b1c3a9ef3626592
  - path: .ai/tasks/done/269-claim-queued-row-conditionally-in-worker_DONE.yaml
    before: 3139e5c27629c435cfe5142b323e612da3277fce841195fac59d31c5fc6baf65
    after: 279b546d38c048e7091d15fdf3d434881f3e21e4ff9f02d4d390e341bc3627f5
  - path: .ai/tasks/done/270-settle-legacy-delivery-by-cohort_DONE.yaml
    before: c37be1c149dc866d984aa8b736d3a1eb8275d3660f73db1ea3e5ef6247003e79
    after: 87be171e87af48122f1982004110704123956f7f3f6742febc97af1684eae406
  - path: .ai/tasks/done/271-verify-legacy-delivery-lifecycle_DONE.yaml
    before: f09a9a8ac9f13030c78781a087b71288dfbf1897c893f33439f78b0557541eaf
    after: 0a483c2e01aedbbaf6f93e5cab75806eeaf4befdb3175224096a27072f42fb60
  - path: .ai/tasks/done/272-correct-operator-processing-docs_DONE.yaml
    before: 32b85017754b6af7b045befb78c7056037e2388a4144084fc8ad583aa7f17b2a
    after: 89291996d80613bd341c8b41a9f3bf3efff3714f54994e3ea92305e2b8e7aed2
  - path: .ai/tasks/done/273-publish-upload-storage-unavailable-contract_DONE.yaml
    before: 8b00d71323cade958721c1ee7b33215b60f8c9bb6cebc2a2577c9dccec65e68b
    after: c41ecc00c2ef3c1705dc19c305802435a8d43ce8e57b66da3c7b1003ce2debf1
  - path: .ai/tasks/done/274-add-staging-volume-guard-and-reserve_DONE.yaml
    before: 6f879e4429d5c337f0f114a6ffe75dd8b25ee4f28ff51a8e66afcfdcf17caf4d
    after: 8c4f53da24c3076924b68212d93b032d4ecec9e33a14ab322f7d4aa1af670c58
  - path: .ai/tasks/done/275-enforce-legacy-upload-capacity_DONE.yaml
    before: c869187375b3c205d589e542af2a2e91a5e6c60f1af5186e5e9e8b77d99dedc4
    after: f1ef4bc43331c613dc5580249895fee1474c6952ec0b7cc3fccf0172aa5a3ce9
  - path: .ai/tasks/done/276-serialize-batch-locks-with-locator-stripes_DONE.yaml
    before: a71b9a797ae2f23ae6e9427c2b63707f4598f7f3ddfc4661f786d144285c4557
    after: 448ea1fd23b5f547b2e581b871f7d434ec787ee0d071a8cdadae1f561f0df0ef
  - path: .ai/tasks/done/277-retire-batch-locks-with-bounded-pass_DONE.yaml
    before: d48b37240c97770026460a996d59740ddc8c14cc4f4d8ba7ccef51c0ea33e816
    after: f344c3d54ad2eb44e6289f0a9f427523e287173c7e4f4401be020d8b5ea2b0a5
  - path: .ai/tasks/done/278-enforce-managed-and-worker-capacity_DONE.yaml
    before: 865c0f8f2fcf362c788572cfb4c03084a9fded01f0390e83a4ac589246654683
    after: ef5848e1673b2bad025bc713e9713552b799eaa91ab800500c0c0acfd6d2224d
  - path: .ai/tasks/done/279-resolve-upload-residence-under-configured-root_DONE.yaml
    before: 71e091a1c2e3b382f7a18b0df56035dd9ee052ccc2467e98f6096349bb2b2414
    after: bacbb8a1635e261335be0038d132bf64bea880f8b3999c2c2baa6022798d43d4
  - path: .ai/tasks/done/280-align-staging-residence-config-and-docs_DONE.yaml
    before: a3fb6ad335de157ee62f1fe2027c97ae004bef1ad8734e54927b29fdb6016be6
    after: f38d1d1d338ea45ed05ad90a47f30a240b069f3bc7a1f70cf4384b7e656a9f97
  - path: .ai/tasks/done/281-publish-capacity-and-lock-operability_DONE.yaml
    before: 92f57d5d5869a20c16a4d5aabf26b706743174393ed674200b0bdfa540640247
    after: 7ce8f4adbc3a3f76590e18b49dcdc278178cdec34f488b09838845459b9d30b4
  - path: .ai/tasks/done/283-move-cleanup-sweep-to-configured-residence_DONE.yaml
    before: 6e326ead187d879ce8719b71a92d677702cdb48ef1bbb701a2af2d93b1c983c1
    after: 2adb25d833aed1e8a4eeea11bc7003a958c3f5666113363e2a3a9ed838881ab8
  - path: .ai/tasks/done/284-document-legacy-delivery-lifecycle_DONE.yaml
    before: 170e23e4727098051bf2f1b275510b5071bda69cbdcc12427fd30298399d0632
    after: a67fcee8793f397f714faf871d7ff65c86c896104fd88c17b2e1ff618624fe18
  - path: .ai/tasks/done/285-tie-worktree-purge-proof-to-source-content_DONE.yaml
    before: 993170062d590d0d3d2c963cfe326b51ba893b8bf60426c9c4dac162f5ff6928
    after: 218112364b7a2605dbd44fe94afc33c5a9379182452943e2e819b25ccc8aa314
  - path: .ai/tasks/done/286-run-worktree-lifecycle-acceptance_DONE.yaml
    before: 06db7fb0f28a5b9b6daaacdb8e4de19bca7863a20ecb8d3626bf06674d0bce66
    after: 0e05b1d4afff3c1ca92beeb3ee7a0ec260b79efe1b667ac3fa5b9b31f2c1330a
  - path: .ai/tasks/done/287-retire-legacy-credential-get_DONE.yaml
    before: e2d7aac182b51fb3b19204206fb5d88708eb5cc8d97f9faba1030957bcb444ea
    after: 38b9afc1370ee01b341cac7cabcc06ab7d544e08d0d806b318bede15630a665c
  - path: .ai/tasks/done/288-scope-dashboard-data-cache-to-session_DONE.yaml
    before: b1a5ada6a4deeab55331cfdb3a6b6e9d6bb1954a46b5d8b3dda69517b7af0e77
    after: 25e30008a122d605172315c151c9ebee3d091b0d64557d58cbd70c3af6ccfcd5
  - path: .ai/tasks/done/289-classify-dashboard-access-check-faults_DONE.yaml
    before: d97f444a8d454d124161f48bb892c5f4996b3c0c9903201de9eec6afe25a7071
    after: 56d86abf22207bb93ede5adf4ee14371380473b0f895f504f41e29a4d02aea46
  - path: .ai/tasks/done/290-restore-permission-denied-on-layout-role-denials_DONE.yaml
    before: f24b89d471da8f90fda80b4d86298b6e1c676376f5705320812c7e793a3e63c7
    after: 255423c037887c50b676b0169a688682062c779332d546404739e921bdedb293
  - path: .ai/tasks/done/291-keep-integer-and-float-dimension-categories-distinct_DONE.yaml
    before: fcc75484135083852ac90c5ebe868933507582fd7093ad0dd3051977dd2701e3
    after: b2dd65dc6186b303ee4b7376c2a8afc5c86b9b712bb54ad70db1ab615e159ad2
  - path: .ai/tasks/done/292-reset-standalone-dashboard-filter-state-per-id_DONE.yaml
    before: 1d67cd5793e3bbf4ede0603e3c3908a4a0a3c47d86a79d9c9bd7dc11da5da3ee
    after: d870f09646cf82ee136e0671ef5aee52a9016240e35ccba544a7d9404e1ea757
  - path: .ai/tasks/done/293-reconcile-ingestion-queue-with-acceptance-record_DONE.yaml
    before: a71f047dbf9c9e9ebf799c4e7330ff77587cff17abf20818a000e8a51fe1ae52
    after: 3573b205a37c2a328d1d180363b78596dae3597440f4317216080e0d4f5ba6c1
  - path: .ai/tasks/done/294-enforce-positive-staging-reserve-in-guarded-tiers_DONE.yaml
    before: 3d3d76172a24c20fb2db9266617007092dc8c0e76b54dba648adb9ff45b4c146
    after: 845fafa19bd47c6862bef1b2c747f1e66f0554181f076cf76adcbff074c75d2f
  - path: .ai/tasks/done/295-enforce-multipart-spool-parser-slots-at-admission_DONE.yaml
    before: b946436f4c8b771589a928b59afdf88f781a433fd265e1f02206d3f165d5f1d6
    after: 5155c0e3ee7d0b8b1d67408c8deb85376ab567466e6a0ffee8eb91a2eff4c7ef
  - path: .ai/tasks/done/296-type-repository-port-and-centralise-lock-refusal_DONE.yaml
    before: d209bc2c3a1af28c90d11f49a1d55136e97e4e8cec3cc12f2cf82982d4a6bf18
    after: c35d2ab9917fd5041127435461a60fc5aa300ddc6a9ea92cead29cdc71719d5c
  - path: .ai/tasks/done/297-converge-ingestion-write-path-mechanisms_DONE.yaml
    before: 59be7f0301b095915cccffb4624a4e427ed48907a4c8bf344cb8783a3d1df34a
    after: 7410fe9f17fa974b959798950c4893570ed0f609029fa02084df3573f16f4b0c
  - path: .ai/tasks/done/298-align-client-failure-classification-and-surfaces_DONE.yaml
    before: a4bcc741932cff56b9100dcd28b293062987012958413ee549a3546ebe1d7a62
    after: e88e9736ef153d08765eb6250f00e9b8e298f3e3b6c5da0ecc69ec8102113c2e
  - path: .ai/tasks/done/299-reconcile-spec-auth-and-register-documents_DONE.yaml
    before: 93683f548960cfba0026ed14c9aa0f76e34be444b6706203fa3e11eb98a93d7e
    after: 345826b64f73867b95e868984555348285ad2b288bcbe1bf55cd584c0fb26bb3
  - path: .ai/tasks/done/300-reconcile-admission-evidence-and-test-quality_DONE.yaml
    before: 93e214d3809f1492a60581e0c92e07631eaf6456caaa72c9c169491710a106ac
    after: e552629ee7019a3801b4daf6d4881b59b4815df0e0c72c22173fd622df40ffe1
  - path: .ai/tasks/done/301-move-theiss-dashboard-actions-above-filters_DONE.yaml
    before: c74532f1d0882abb578db655cb70f19da8993b40b16497eabb96d846bb2d8b44
    after: b016067e47d4b20aca3660f571c2468dff1dc8d1a29c13c221c031862f834e98
  - path: .ai/tasks/done/302-distinguish-neighboring-theiss-series-colors_DONE.yaml
    before: 2f7c2966b470c79c25dbe8e3b66f43c985c88b1add597657c05f942ca2d35f6f
    after: 9127eea0d14c09f1f886519aeb30df4161d4bb890b025c23b7fdbd8ff183bf26
  - path: .ai/tasks/done/303-investigate-theiss-partial-metric-coverage_DONE.yaml
    before: b083a56fcae44a60ce93230cca28fa7e7b4df02949559c7b783cc113e253f202
    after: fc5a87cc85973288044d5074ef30f3c38de0499ced15492aa2a49c8a33035385
  - path: .ai/tasks/done/306-apply-theiss-profile-year-immediately_DONE.yaml
    before: d273ad84a292091dcce86b849115299ce38baceed9a8aa23f1c578c9b30a04ed
    after: e1641a80cdd6bdad45845466ed0169b3e4a58c3d04f16a3d959217238f789739
  - path: .ai/tasks/done/307-research-theiss-dashboard-storage-grain_DONE.yaml
    before: 9fa30b4b92de88f414cb8ca7c96b358104ea666f5f00c50198b3ec20cabfddaf
    after: c9aacc3e1ad8324488367dc5c0a7b8381ea6cc4730d3f0318f84d4541a44ce00
  - path: .ai/tasks/done/308-optimize-theiss-dashboard-storage-grain_DONE.yaml
    before: d81bb34779567608616449c2b5bc0da61cd78298da6195fbad3316023adf761d
    after: d2d2ecc08c5c21472a87369f80698c8c98134e8e38d375c54b411e41dd7ff4d3
  - path: .ai/tasks/done/310-show-week-start-dates-on-theiss-weekly-axis_DONE.yaml
    before: d12c265d95eec3be220ee8db822022cbaefd6b7faa0501bc72fe1fe8a3f0ddd7
    after: ac0f7e820fba26cfdf4c13470fc175fe45bfdba2baa04bda0740df70d4f1bac1
  - path: .ai/tasks/done/311-research-theiss-series-color-collisions_DONE.yaml
    before: f323ed7c547397de1d4e79eb4b60e418afb9c0969e8ed0c72eda96e6e7f23078
    after: 96b6e24846737157e521ca69569dc1398d0f1030d30ebdd1ead2879aec8310f5
  - path: .ai/tasks/done/312-research-theiss-profile-year-request-lifecycle_DONE.yaml
    before: 6bfa4bbb626112732e3fc63304eb8699ef1f46d55353d8aaf772749660f58454
    after: 50a9a8a26cef7331cdfca92d0a9b7e2a75dd0ccd96d1d838b000128401f10a17
  - path: .ai/tasks/done/313-research-theiss-weekly-label-geometry_DONE.yaml
    before: 97ed7c08809f857fc527fdb1b836c17848e460293e0a226588c957524e1b0959
    after: 6b4354c8b699e74a3fa424d9397e4f7bdbd2ebed7aceb00519061bcc30fd29bc
  - path: .ai/tasks/done/317-fix-admitted-duration-truncation_DONE.yaml
    before: 3b396156f8cf9512af9b5b449dcb0dacb354f9283855e3b635dff842a8469d8f
    after: 780772636244a4d796e8c98f359c2cd87be4fbc10212623f20c9442f4d577ac6
  - path: .ai/tasks/done/318-cover-container-upload-residence_DONE.yaml
    before: cec24edf8d7481950618ce9036a5b59700de2dd648b5fb2ff55a73b52162a49e
    after: 3096bc61cad07bd888e6396ab5c1b1699a7dd4cbcedddbe041174f836319da48
  - path: .ai/tasks/done/319-amend-theiss-retained-grain-contract_DONE.yaml
    before: 85ac89401839b8f7d7feabae0f668430ce3cef6def09d374f261e6cba493fc1b
    after: e6a311168dadb9df799587cec23279f38b76797e131f38d55ea7a3f58e925bd0
  - path: .ai/tasks/done/320-replace-managed-graph-uniqueness-invariant_DONE.yaml
    before: ae101f69b2db3bb9ffdfa309ec6d89d020934d9ab78d4c83c7160a8ca2050c9a
    after: 49386d29081f41a83208a04cab05931eda315cf5f3b2115a56911b39ecbcd266
  - path: .ai/tasks/done/321-design-mergeable-generic-aggregate-states_DONE.yaml
    before: 410a20bdec8c4855629a077fcf2d3a6e14e159f23cac32f663bf5e9e72ea469c
    after: 98569cb88cf93fa93c25d98d8c92d6268debb572bfa63ead4f9f594ff9708114
  - path: .ai/tasks/done/322-drop-source-channel-from-managed-grain_DONE.yaml
    before: 1f4f055554da7e23f3f284d019cbc3af99d607f483885eedfae80a215e2f0ee6
    after: c601aeecbdd2e0c2d28312ad39983babec57ff3974fd9332ebcda07138f2ced5
  - path: .ai/tasks/done/323-reset-and-reimport-theiss-development-data_DONE.yaml
    before: f79e000cda28d264a0596f5fd2c9be9c848d6874d6009dede8eb7474dea49fc8
    after: be4738521a275948f58daee62ec86c56674db03485aacb266cf63f46f67b6e51
  - path: .ai/tasks/done/324-update-theiss-design-fixture-fingerprints_DONE.yaml
    before: 06a4639b9e9f62cca422884035642e3d02e244675a40a6c394e98d3024431916
    after: 8d035de66cb719463e8564567bfc8ffd455e4d2f4f05004bb48707e7f859b0e4
  - path: .ai/tasks/done/325-collapse-theiss-base-bar-graphs_DONE.yaml
    before: f671a219d4bc962eab64372bfaefe2c348e98ba29a5a07402e6978aed86c6cce
    after: dc9b38b28bd47c7acbf6f11f3f1e1926aa47a511f67334109b2e3834a7c96178
  - path: .ai/tasks/done/326-dedupe-prepared-templates-per-graph-id_DONE.yaml
    before: 9ec826b456cb85eaa2897c02aef8031aa985791d4e98d88f1d210b1bc87ef446
    after: 2f9b20c3ed65b9937841a57b5b151bb27362966442fef53e9f469bac20162f72
  - path: .ai/tasks/done/327-merge-managed-aggregates-additively_DONE.yaml
    before: c2ec0d70bbbb5375f90cb1956691b545ce5f0e7c9f932c382b9555cfad9f4d3e
    after: fc6642a62a4034cd70b955135e3e48dde1bffd0796d8900b4e6a12a4f18c263f
  - path: .ai/tasks/done/328-detect-append-overlap-at-segment-grain_DONE.yaml
    before: 2f24477a91c40fc789819bd4839fba938680cfa1e140b968ce62e42c6e0eb71c
    after: c62c6849e3e0650a86a42c31d44b517efdeafba1c302226f11df2cbec7709cc2
  - path: .ai/tasks/done/329-expose-three-level-append-overlap-contract_DONE.yaml
    before: d9633a9274c485b41b153db55b07e01bf17ddc6383df38b1fea86446656795c3
    after: 7d6d527f95607fd3049dde99785814ba5d91f64fa61be390cc23f3dfb8b12393
  - path: .ai/tasks/done/330-prove-batch-publication-idempotency_DONE.yaml
    before: 9259698261602c877a1973a61ebbf574ac2dbc4e8ab9e427d4138b1db3e9fcff
    after: 2a7bb90ab02099e94877f0a344acbeaeaeda4790be7bb1560f32041f707aadea
  - path: .ai/tasks/done/331-fence-append-detection-under-publication-lock_DONE.yaml
    before: f7ba2296658042227fd15bf122dc4f3a26b8a9ec544a12f49deb29e9b1093fc7
    after: ae2cdd8879a35288a6e1f5c2ad633da76ff35618f5606b4875a022b3c4a605df
  - path: .ai/tasks/done/332-keep-reset-and-overwrite-replacement_DONE.yaml
    before: 0d8520ffbea0d505654eaf98e1796e3fa11f8ef01f281cba1e9322095277f1f4
    after: ab5e4e9879ff56e2f70cadda244684243ec0923db86be20efe671118ffb2bb77
  - path: .ai/tasks/done/333-review-product-wide-append-consumers_DONE.yaml
    before: 096d44a5a06353c6f2b4d2c0130b7e916eafa9f3fab30f846bf769d7e6238151
    after: d506329de8ae4a6374d208aea225b1760fca50ac89f8b2bbcc2ca8106e71eb70
  - path: .ai/tasks/done/334-publish-append-and-grain-contracts_DONE.yaml
    before: 17622b60c65d83c1658666eab1187b604dc742c763383f7a1f0414950663d8f8
    after: 35e45317c3bd0fbe6417279513e1978c451fd3485125281c53ce83b81b20cbc9
  - path: .ai/tasks/done/335-apply-collapsed-theiss-definition_DONE.yaml
    before: 7bac525b697144a0e7532287e7205263d6885218308887fc05d9b5fc00b245e5
    after: b1dccf9616a725e353cd81686dc3d3c1670e66c51dce171b6197fb9e70cd6409
  - path: .ai/tasks/done/336-verify-collapsed-graph-and-parity_DONE.yaml
    before: 242eb62ff3b6a3522dcb5d7be8d7caa23e488868ba68df348e3f23d453501146
    after: e2768745045f65a1ab3f5cb0fc6c5ce7b67b000ec55aa00260237b7acaa2ddaf
  - path: .ai/tasks/done/337-verify-managed-append-path_DONE.yaml
    before: b2574d8a1db7d576dda1cd55c1801b10fc4e45ef68e116fce6c7dc828ebb88a9
    after: ae86acd906893fb66ac3bf113d4c9fc4d7975401f683e9d02a7ac2acc3d1efb0
  - path: .ai/tasks/done/340-trace-theiss-category-access-failure_DONE.yaml
    before: 52c72c42f90700714c71c7a0b236542d442259db593266167b302b1f4abc6a39
    after: 7d88a86a0b18f4306d02553cf021d22df996c668aff5fd80ba53aaafda6593e8
  - path: .ai/tasks/done/341-recover-theiss-report-after-category-query-failure_DONE.yaml
    before: 26bd02ef6dc140099413641b1204a38aada0464fe1829c8d56851bc4206dd067
    after: aec3fb7f4a45c9be1695ccf01583bbc5a8eedea9eb821573906554dc76ad4b73
  - path: .ai/tasks/done/342-research-complete-chart-results-and-capacity_DONE.yaml
    before: 0e636a471055f219aecf8ceecb09944e92180827b2ba8af53a5f046cd52bb300
    after: 81a40358a440ecaff25bfc21cdc5ad518f348e6ef01b88f6232401dbc053c1e1
  - path: .ai/tasks/done/343-guarantee-complete-chart-results-by-default_DONE.yaml
    before: a65b8b646fbebfe6473569f62eab0d07e18ec351baea1b9b5ed97b5c1e4e5a58
    after: a0308ba4c14c20c25c5aa4f9beaccfed0fcb07b09b4d7e48008e8a3d58d43b21
  - path: .ai/tasks/done/344-restore-live-theiss-profile-year-switch_DONE.yaml
    before: 9845e92372fd72e50acb4e337b219c04b6e5e688dc7077579649a9847e098f8a
    after: dc45d813799bff3e4c8bdd81e7235a922980560e26d017e6c0337f24f871388d
  - path: .ai/tasks/done/345-separate-theiss-actions-from-filters_DONE.yaml
    before: 7784c97181025ca876a6b9194a53667e6acf7ef45f082012cf29c2923f08cf61
    after: 1492a87b21d8139c69f7af1716a297adf4f8e927271b0f71bf20440d6fc6d837
  - path: .ai/tasks/done/346-trace-dashboard-series-color-collisions_DONE.yaml
    before: 55bb146b81bbea1e21b33ede22af5bb1397e675779d16b4f6bb90e4a56bbd199
    after: d24f553119e77a5ec52a5a11cdbc890c7f3e35ff9e44fc875115a366aba1390c
  - path: .ai/tasks/done/347-enforce-distinct-neighboring-chart-series_DONE.yaml
    before: 4bed1f279ce52a6615c9fdc5f41198ce07b22251a50ce4ca184a358b1a3b2817
    after: 46099dad0ec530a9cd49fffc166cfb51825b58048ae9739b0da1b045c40a4450
  - path: .ai/tasks/done/348-research-upload-success-notification-lifecycle_DONE.yaml
    before: a61047da194200578b8afe7a5331658a3ef4b511eea1deddee7d3b4c9554e8a9
    after: b4bac351e4c27e7a724135c2ac1ada4fdc5e9d216890ba37aa9bfcc026030da1
  - path: .ai/tasks/done/349-design-observable-managed-upload-stages_DONE.yaml
    before: a632c00a713d1ec052397b14201535ccca44bb40d8222694e18c75442cf55c67
    after: 9f9b717a08dd223958433395a4609edd003aca1ffce682f409aa36d2093083ce
  - path: .ai/tasks/done/350-publish-measured-managed-upload-stage-progress_DONE.yaml
    before: 2883323cc620613c9ff234575dcc351075aadde33a5e39836253bc1c10e046c3
    after: 129e2f5432ef9a8e5c9f4e564191f517111e5f3865297c3cad614ee329b0d016
  - path: .ai/tasks/done/351-render-clear-managed-upload-stage-progress_DONE.yaml
    before: 1956086ba0ac2635bc1a1a94ab507d8573b7a5fc79e14fb2a2392b2c40efa226
    after: 7c737ad19f4321e4c8b2a9d7a65685b2838c3e8bf5abb433d9e1d1b2864d4681
  - path: .ai/tasks/done/352-correlate-managed-upload-stage-logs_DONE.yaml
    before: 08814b65deffe6751a13a2d9371165cd82ec3d7e32a051da0b5220f87256a836
    after: aaa66b72d7bf3fff101014c4a11355907d9da2fc6bc8ae386febf552964ad446
  - path: .ai/tasks/done/353-audit-log-and-temporary-file-retention_DONE.yaml
    before: 0ad312ecd9f56246ae4c54fb4e00c500ce36e2db4589b468a4097bf49c1e6757
    after: 46422d94705d3ca575c28e7fe066daa4671db83444ca53a6f56f123eae612d04
  - path: .ai/tasks/done/354-bound-log-and-temporary-file-storage_DONE.yaml
    before: cd76c990ddb6cd9f89e1bb954b9158bf90070fe2b5c252126a5aa7bf2218c7cb
    after: 013aaeceab5fe11bf6aee0a3e3197d2e61a225065c5e17e889c87f96ff7a2404
  - path: .ai/tasks/done/355-prove-plotly-weekly-zoom-label-feasibility_DONE.yaml
    before: da2d13bda393fee8b6dbe1fe15dc46fc67b1b128f5898d9e31a67853a9b16425
    after: 5726437eaeffb206695ad588ab36d1e2ebb429f7e8739975f848bf2efeb0922f
  - path: .ai/tasks/done/356-adapt-weekly-ticks-to-plotly-zoom_DONE.yaml
    before: 384c40631e39c1e182786f233dcaf23dd332d6c568ba610bd11eba187c379426
    after: 882881088befac6717f8dccf81f80dd8b425433726e412735a62eb9e19bc0c99
  - path: .ai/tasks/done/357-benchmark-theiss-old-and-new-inputs_DONE.yaml
    before: 2c7d211a472f38d45e950a5dca8b36cc7681ecdf9e30ad2a3dc7882eed308c86
    after: 84c19c6985d3fccca800fe667206e71ee6a43055b355da3376b4aefff579fca2
  - path: .ai/tasks/done/363-stabilize-managed-filter-option-selection_DONE.yaml
    before: e454a83b80f66a2201a9cb4bd47dbcb5607482bf3e5d2fe5e72ae78b1465cdb3
    after: c3fe2951c88e341f71d303342fce94a7d85f6fad281f1306041f7f3537a7d5ad
  - path: .ai/tasks/done/364-research-managed-append-duplicate-detection-and-correction-semantics_DONE.yaml
    before: 4df7b7837a4e5763299ce2c66e2fc45686a809de8e34e404aeede4829d37ba53
    after: 816d8f0fd7fb22cc53d5a2086b348168faa3ef633ade53699a43e641a5deedc1
  - path: .ai/tasks/done/366-managed-append-full-key-duplication-warning_DONE.yaml
    before: 8babedf4b0a3b4f95d8492fb1dcb877cbfd0647cd5f3117a714715a73c360a5c
    after: 1ee6d8375b0deec5e2cc49bb8682abcacb8c4cf5f86f1c0ec7d4ad620bc57475
  - path: .ai/tasks/done/383-research-canonical-planning-model_DONE.yaml
    before: 237795a28f5b243a3218d1e23429f8c1e8a37c91488a9bf64cd9f5e7d7f11496
    after: 44b6e00b8f67f9fb7204b7fee210259a6be1e6bc972d4bb5234b962bd74524a1
  - path: .ai/tasks/done/384-add-objective-ledger-and-canonical-model_DONE.yaml
    before: c9b96a6a32d1c22dbfbd0d6778fa6c19cae1f4471ba3e98fac6c1e13b7843980
    after: 750c3fc91e9bf62ec22518621902bde27da969148c67f94bd6ed048d5864ca38
  - path: .ai/tasks/done/385-document-objective-ownership-and-closure-contract_DONE.yaml
    before: e24f1f59e8501233ad653fa18e7a81e1bbd12a4cf780a5dd505985a506be5a00
    after: 35c7c9e161f0c5adc0c6aa098eb3459e82c1850cb0671c3b6bd664cf858f3ce7
  - path: .ai/tasks/done/386-implement-shared-readiness-and-integrity_DONE.yaml
    before: 0868cdf5b02c37bd57d167a2816b1e0066cad57bc8163640fe142f94a9ffe1c7
    after: de7a176f4b828e7d0b8a4f32263dcf7cac7425a40ca1865338392c29ef8b0d2b
  - path: .ai/tasks/done/387-implement-objective-lifecycle-transitions_DONE.yaml
    before: dc9f1ddd0c7e5997e64e1b4c5f71f6e724930162edf53bc97dbbc4b2ab61b08f
    after: 8159fe1b11c3a943bbcfee6263031425a12c654ee692376e726b9e5bc55f836f
  - path: .ai/tasks/done/388-rewrite-plan-tasks-as-canonical-procedure_DONE.yaml
    before: 2dcd1d4d82f1b483724d5c8c744a00fd243d1823970798856c233962e138fa80
    after: c1d496f455851bc2b128fe2586f4142a928740aaaabaeb17478a73ad27e9f7f0
  - path: .ai/tasks/done/392-generate-living-roadmap-hierarchy_DONE.yaml
    before: a7c43e3a192045af1e6d6ea53ee1597e2d9c12e6d4e68ce981f9fe7bc52ac9b9
    after: 39564a17b310454de92e8c67e8628ca55300b927c1faa89c3c84ebc1981962c6
  - path: .ai/tasks/todo/210-wire-dependency-checks-tests-and-release-gate-into-ci.yaml
    before: 4b6576b03fccfbf1de75883c09cec56e8e401c620d9d09a6e973c145daa0abad
    after: e42b07c3a17d6997ac6d77bf416be786cbdeccbde9c2c30116809b499d20b6e4
  - path: .ai/tasks/todo/216-verify-theiss-dashboard-read-and-filter-changes.yaml
    before: 9078c3815c1a0b8f27c542a7496c5d5e53b320b86b831d0b65f6174a63af1a11
    after: 6b102407564649861f13904288c7cfa04e74a81ef4ee01745b8e4876be6738f9
  - path: .ai/tasks/todo/252-qualify-release-images-and-rollback.yaml
    before: 4e370d1b75fdda4574c95652d958277e2e0ef3a3e506d9aa1bab9f964c0b5947
    after: 21bc13ff7b7ded9417b87627d2cd18c2ec3956d81217f6252d5f63661cd503e8
  - path: .ai/tasks/todo/282-validate-joint-ingestion-release.yaml
    before: 6a7aef8bb5dbb8a4b10abd0a59bab7f9ee902ebbd7f68a5add18dcab22aadcaf
    after: f0641bb127105de9aee1d62e893258fbf164f3ddef1ee98d70360e98c6325dfc
  - path: .ai/tasks/todo/309-verify-theiss-dashboard-storage-grain.yaml
    before: 8e0c2a840ff36acbca96e3301fb45eaded30a8b2edab942bd1b59ac5a70ba1ae
    after: 45cc669ed88192a32ffa42727a9f5ce56c21fe5bc0c2d803f424c0d681fb44fa
  - path: .ai/tasks/todo/314-verify-theiss-series-colors.yaml
    before: f45f38a73f189bcceaaa158c4f5c9423218382a060b82de79dc4bdda9b9c1861
    after: a1cfe19b8f492898be2d39bd0c3411e0c6bb97b71eaa71eeee66e400ebab761f
  - path: .ai/tasks/todo/315-verify-theiss-profile-year-request-scope.yaml
    before: 60b4747d6b54b6bdf96c0fb7af28ab170ecf8d499e317ad58cd06e8b83e79d30
    after: d12a702ccae9073fd23e27004a851b3639c0671eb2a375eaa7ebadb4eaef81cb
  - path: .ai/tasks/todo/316-verify-theiss-week-start-date-labels.yaml
    before: 8adbb62708e07e18d571407fe1d000b746a97f26c960da4d05ab7a45a9e5598e
    after: 75188e51eef3c60894ad94a5560cf6fdb2beacb6c4ea8b83d34c8ade9f340cab
  - path: .ai/tasks/todo/338-agree-generic-mergeable-state-design-and-decompose.yaml
    before: 52d41500aa283aad8344bfe71f2d4f9a75875404fa687c90eb8f94d1cbff05ad
    after: d2a13925af6303b736c6075d7b9433edfaf226ee2ea1ba34f4a87221f7bfa11f
  - path: .ai/tasks/todo/339-decide-aggregated-dims-gin-index-necessity.yaml
    before: c4718145a5b9b4ef282ee0b90638e3cb5a1d00702aba815007214f04c263a4ce
    after: acff6daf9f9efe7b5ee23968345d0ffa1cf9217026663de8aafe9cdf2a403163
  - path: .ai/tasks/todo/358-verify-theiss-category-query-recovery.yaml
    before: 20fa7bbf1ba1f9239e21a32c6e232813c12417784c0ed1e9e606a21c17122869
    after: 51e5de78e89426963025068637dc10cd6ae3eb8b136cfaeaee1eaa5d81fa65f7
  - path: .ai/tasks/todo/359-verify-upload-progress-and-logs.yaml
    before: 627ff4839f1994bb7129526162939bddca27479d7cd4793530452bc870a2e6f1
    after: a77983e1429a9cac327a16664fefbcae70be37605e2ec31b672ff237e4c65233
  - path: .ai/tasks/todo/360-verify-theiss-input-performance-campaign.yaml
    before: c9bbe96ff12c452132671dffee0d5583b898fc87b0abf560fb3c62dddf350c07
    after: c64e116d9a61eac407e9053335e4c00a786a70791f7003caef72cdb265004f0d
  - path: .ai/tasks/todo/361-verify-log-and-temporary-file-retention.yaml
    before: 15e813bb74ebcd4a523d397d2d9ef25fd03d09753a92d2977bb8b18607ec1e21
    after: a63c76681dd0c37fdb5de71b0be0630c7cd28df06a405237aa773685a9a0846b
  - path: .ai/tasks/todo/362-verify-chart-completeness-and-volume-limits.yaml
    before: a953d3b84da10123a6c2edff3f40a764d6b865ffffa0488a10f1dc1d4e61a857
    after: bb990187e61e120ca693235c1c42a2656292541547ec32dfe701f8b63a81add2
  - path: .ai/tasks/todo/365-remediate-managed-read-path-capacity.yaml
    before: 42bee2a317ab3e8afcc5c5ea332adcb0646130efbe7eb67f1f012f1bc86ca662
    after: 97b1289b8b762f3b73bd6ef56d5497b9cc2d2c367e1442b032e6929ff24460b4
  - path: .ai/tasks/todo/368-implement-managed-upload-success-notification-lifecycle.yaml
    before: 482d9009b52ede0bc8a9e09073c2334ca111a75e647030216e7a94d14e5bfc38
    after: 1c473ee2e71808f4eb862aad828593901f3d51d86d2e62b6de2daed263b1b495
  - path: .ai/tasks/todo/369-isolate-chart-rendering-from-draft-filter-state.yaml
    before: f96c5714d329da758cb81d048059cae4eaec3bdd697ac46eadd252304057dae4
    after: 41dbe43408dd66f3bcf1e1444cc20a60ed49a36734b3b1dc8f2ae1024c70b004
  - path: .ai/tasks/todo/370-make-observed-date-bounds-index-supported.yaml
    before: 17d0d8999718f944ded64102fd485182560c81d2a5055b57ca9d5a4a37637d0c
    after: f47954aac24a9aac7074b2045fbf4cc4655af8213d77e0dad0fc0b16607ab992
  - path: .ai/tasks/todo/371-key-option-context-by-row-predicate-identity.yaml
    before: fa70ba15ed5fd9ce64200150cb4f18cb3711aa2f6241e68021d55771e0f21b13
    after: 0726258bd86d9805d4a2d348284b7d71be39d25b44b045c6604ca645159ade0d
  - path: .ai/tasks/todo/372-declare-uncomputed-coverage-on-options-only-reads.yaml
    before: 6c693b611b6f1030116bb4c8a2d4d5f3830182cfd5dbe366cfc2d35bf1812d09
    after: 54c2f7d9ad8e9f75ae6e8aef2b26203edff27b63cad1f7efbb59287bee9e1074
  - path: .ai/tasks/todo/373-establish-per-control-authoritative-validity.yaml
    before: 9cb31dd911c00d59b97063faf59c3903d2305408c75be1d22c8e7f92614c7301
    after: 296251fdadf8d097449bc956317f51734d5e3823d27f27100a8454c6fc82a94c
  - path: .ai/tasks/todo/374-declare-filter-dependencies-and-gate-apply-on-evidence.yaml
    before: 49e1e12523908477c395e129396bd5ebbf39c6d19fc90aa031809c43ba56c800
    after: ae96bc8543288d88aa280ce52799b5abed65ea14dda0d7ef0b099312c318c557
  - path: .ai/tasks/todo/375-audit-dashboard-template-compliance.yaml
    before: 904adbf7aacc0ba6c146715dc1a5a588de98d3d1f27c176c0f3ac126aa8425ed
    after: 99ff7e3742e904f547607b138c31a3fff5cf295bd4f84536a184042f2428a6ea
  - path: .ai/tasks/todo/376-remediate-dashboard-template-compliance-gaps.yaml
    before: 0d73ae13dfdbc24d6f56b0be7febd8e7352009838a711654652921480205befd
    after: 60278b7254040554a553248c2cd51cc3876761ec753ff41753c9062557b82e4a
  - path: .ai/tasks/todo/377-protect-frontend-interaction-contract.yaml
    before: 062010875d02a1fda02565f151ea3d12b9cebfd04ad7eeb9250ab69b31572d3a
    after: 3addfea8d6fa5b812468a4f69d989632b8481afb42c75aa16d5fb88ab22c19a5
  - path: .ai/tasks/todo/378-protect-option-read-contract-and-benchmark.yaml
    before: 9c199719335c84ef9ddcb957b6bf1128b6250b28bd76793884afb14514960e0e
    after: 990bf58c64ac0489089a0f5bff75e29de096977ecd756456d5ca48fdea1a5192
  - path: .ai/tasks/todo/379-document-dashboard-interaction-standard.yaml
    before: e9beb82cb19d70b8984fedfbae0ea0f9ce3b96a25868e079bc8c31242c1e9de6
    after: 8bc236d88df140aea96c1d2699ddf782e95b68782ec3bca944de1026e5d3d023
  - path: .ai/tasks/todo/380-document-managed-query-interaction-contract.yaml
    before: 97afd0d9da45425d3f877a8ee4c73439bb591a33bed890e9a150ac59514b7698
    after: 0931be2a48bc48464cebf309a46e9e27043ac9bba16cb5092240d269900a47de
  - path: .ai/tasks/todo/381-document-dashboard-template-authoring-guidance.yaml
    before: 12072550168b5ed3b75598da38b07cdb37799460d1be03fef3bf43e0fefa96f8
    after: 0d1a81f666dce9e6eeae3d594d5f7f685c7e5a7a73196b23f77e6b55f4dee839
  - path: .ai/tasks/todo/382-verify-integrated-interaction-and-performance.yaml
    before: 6b2e7f5a5b56a361faa658ca9b83a362c5fb6bf7af558eabac7c9e06efb832ad
    after: a862a3d45f4d16c2931b0a93b92142b27fe38bf584f3c596e3197a0b5ca4197e
  - path: docs/roadmap/archive/2026.md
    before: 1f56a966aed0d247e8dd7bc8480165c0a8e626bf07e5dbfd83dd446bb4603875
    after: 1c62b467fb142ae426dd4cc7b74b49c3853d209565505c32fc98bab518253feb
```

## 1. Counts

| Measure | Value |
| --- | --- |
| tasks scanned | 148 |
| `done/` records scanned | 115 |
| records classified | 103 |
| unverified-legacy | 9 |
| research records retrofitted | 14 |
| objective membership writes | 111 |
| files written | 137 |
| warning classes after | 7 |

## 2. Actions

| Kind | Subject | Path | Change | Evidence |
| --- | --- | --- | --- | --- |
| classification | 209 | .ai/tasks/done/209-configure-renovate-update-proposals_DONE.yaml | closure block for an already-terminal record | 592194d8 2026-12-03 docs(ai): accept dependency tasks 207-209 and add nginx image qualification |
| classification | 248 | .ai/tasks/done/248-prepare-github-actions-pr-checks_DONE.yaml | closure block for an already-terminal record | d7ff8516 2026-12-05 docs(ai): record integrated batch 85 review and task dispositions |
| classification | 253 | .ai/tasks/done/253-verify-worktrunk-opencode-desktop-lifecycle_DONE.yaml | closure block for an already-terminal record | a51d01af 2026-12-09 docs(ai): close task 253 worktree lifecycle verification |
| classification | 259 | .ai/tasks/done/259-type-processing-failures-at-source_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 260 | .ai/tasks/done/260-map-typed-failures-at-boundaries_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 261 | .ai/tasks/done/261-infer-yoy-entity-from-declared-groupby_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 262 | .ai/tasks/done/262-validate-graph-grain-before-persistence_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 263 | .ai/tasks/done/263-rebuild-filter-vocabulary-unconditionally_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 264 | .ai/tasks/done/264-guard-append-measure-key-contract_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 265 | .ai/tasks/done/265-unify-numeric-dimension-identity_DONE.yaml | closure block for an already-terminal record | a708adb4 2026-12-09 docs(ingestion): remove residual legacy-repair instructions after 266 cancellation |
| classification | 266 | .ai/tasks/done/266-repair-legacy-numeric-dimension-data_DONE.yaml | closure block for an already-terminal record | f026d3ec 2026-12-09 test(storage): retire stale task 266 references in dimension-identity docstrings |
| classification | 267 | .ai/tasks/done/267-derive-deterministic-legacy-job-identity_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 268 | .ai/tasks/done/268-compensate-definite-legacy-acceptance-refusal_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 269 | .ai/tasks/done/269-claim-queued-row-conditionally-in-worker_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 270 | .ai/tasks/done/270-settle-legacy-delivery-by-cohort_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 271 | .ai/tasks/done/271-verify-legacy-delivery-lifecycle_DONE.yaml | status done and a closure block | fc0aa701 2026-12-11 fix(tasks): correct documentation and record drift from audit 282 (task 371) |
| classification | 272 | .ai/tasks/done/272-correct-operator-processing-docs_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 273 | .ai/tasks/done/273-publish-upload-storage-unavailable-contract_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 274 | .ai/tasks/done/274-add-staging-volume-guard-and-reserve_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 275 | .ai/tasks/done/275-enforce-legacy-upload-capacity_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 276 | .ai/tasks/done/276-serialize-batch-locks-with-locator-stripes_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 277 | .ai/tasks/done/277-retire-batch-locks-with-bounded-pass_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 278 | .ai/tasks/done/278-enforce-managed-and-worker-capacity_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 279 | .ai/tasks/done/279-resolve-upload-residence-under-configured-root_DONE.yaml | closure block for an already-terminal record | 3b67b89d 2026-12-09 chore(tasks): correct the done/279 record and re-author task 293 (PA-ING-06) |
| classification | 280 | .ai/tasks/done/280-align-staging-residence-config-and-docs_DONE.yaml | closure block for an already-terminal record | d1de95f4 2026-12-09 docs(plans): correct the B18 blocker set and plan 86 historical rows |
| classification | 281 | .ai/tasks/done/281-publish-capacity-and-lock-operability_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 283 | .ai/tasks/done/283-move-cleanup-sweep-to-configured-residence_DONE.yaml | closure block for an already-terminal record | d1de95f4 2026-12-09 docs(plans): correct the B18 blocker set and plan 86 historical rows |
| classification | 284 | .ai/tasks/done/284-document-legacy-delivery-lifecycle_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 285 | .ai/tasks/done/285-tie-worktree-purge-proof-to-source-content_DONE.yaml | status done and a closure block | 2868b4e5 2026-12-08 fix(worktree): tie purge proof to source content for task 285 (no milestone) |
| classification | 286 | .ai/tasks/done/286-run-worktree-lifecycle-acceptance_DONE.yaml | closure block for an already-terminal record | 949c45d3 2026-12-09 docs(worktree): record verified removal semantics and close 254-257 PENDING items (task 286) |
| classification | 287 | .ai/tasks/done/287-retire-legacy-credential-get_DONE.yaml | status done and a closure block | 0b3390d7 2026-12-09 feat(api): retire the credential-bearing temp-password GET (task 287, IA-01) |
| classification | 288 | .ai/tasks/done/288-scope-dashboard-data-cache-to-session_DONE.yaml | status done and a closure block | ce0c80be 2026-12-09 fix(client): scope dashboard and data caches to the authenticated session (task 288, no milestone) |
| classification | 289 | .ai/tasks/done/289-classify-dashboard-access-check-faults_DONE.yaml | status done and a closure block | 45309815 2026-12-09 fix(api): classify dashboard access-check faults at the API boundary (task 289, IA-01) |
| classification | 290 | .ai/tasks/done/290-restore-permission-denied-on-layout-role-denials_DONE.yaml | status done and a closure block | 8bfd6626 2026-12-09 fix(tooling): classify the layout admin gate in the API inventory (task 290, IA-01) |
| classification | 291 | .ai/tasks/done/291-keep-integer-and-float-dimension-categories-distinct_DONE.yaml | closure block for an already-terminal record | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 292 | .ai/tasks/done/292-reset-standalone-dashboard-filter-state-per-id_DONE.yaml | status done and a closure block | 5f760e52 2026-12-09 fix(dashboards): reset the standalone filter state per dashboard id (task 292, no milestone) |
| classification | 293 | .ai/tasks/done/293-reconcile-ingestion-queue-with-acceptance-record_DONE.yaml | closure block for an already-terminal record | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 294 | .ai/tasks/done/294-enforce-positive-staging-reserve-in-guarded-tiers_DONE.yaml | status done and a closure block | 21d5c8ed 2026-12-08 feat(config): enforce a positive staging reserve in guarded tiers (294, PA-ING-06) |
| classification | 295 | .ai/tasks/done/295-enforce-multipart-spool-parser-slots-at-admission_DONE.yaml | status done and a closure block | 873d3343 2026-12-08 feat(ingestion): enforce the multipart parser-slot bound at admission (task 295, PA-ING-06) |
| classification | 296 | .ai/tasks/done/296-type-repository-port-and-centralise-lock-refusal_DONE.yaml | status done and a closure block | c3fd81b9 2026-12-09 style(identity): apply ruff format to the task 296 typing edits (task 296, IA-01) |
| classification | 297 | .ai/tasks/done/297-converge-ingestion-write-path-mechanisms_DONE.yaml | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| classification | 298 | .ai/tasks/done/298-align-client-failure-classification-and-surfaces_DONE.yaml | status done and a closure block | d2002c15 2026-12-09 fix(client): align failure classification and clean the chart and log surfaces (task 298, no milestone) |
| classification | 299 | .ai/tasks/done/299-reconcile-spec-auth-and-register-documents_DONE.yaml | status done and a closure block | 6ae438bf 2026-12-09 docs(spec): reconcile the issuer statement, the auth flow and register D-05-J (task 299, no milestone) |
| classification | 300 | .ai/tasks/done/300-reconcile-admission-evidence-and-test-quality_DONE.yaml | status done and a closure block | 7527861c 2026-12-08 test(boundaries): reconcile admission evidence for task 300 (no milestone) |
| classification | 301 | .ai/tasks/done/301-move-theiss-dashboard-actions-above-filters_DONE.yaml | status done and a closure block | 4971141d 2026-12-08 fix(dashboards): move Theiss V2 action row above filters (task 301, no milestone) |
| classification | 302 | .ai/tasks/done/302-distinguish-neighboring-theiss-series-colors_DONE.yaml | status done and a closure block | b794f08a 2026-12-09 fix(dashboards): neighbour-aware series colours for Theiss V2 (task 302, no milestone) |
| classification | 303 | .ai/tasks/done/303-investigate-theiss-partial-metric-coverage_DONE.yaml | status done and a closure block | 86e1f360 2026-12-08 docs(research): record the Theiss G01 coverage no-go for task 303 (no milestone) |
| classification | 306 | .ai/tasks/done/306-apply-theiss-profile-year-immediately_DONE.yaml | status done and a closure block | 1942a07e 2026-12-09 docs(ai): record the Theiss validation and align the 306 architecture notes (no milestone) |
| classification | 307 | .ai/tasks/done/307-research-theiss-dashboard-storage-grain_DONE.yaml | status done and a closure block | f4a8eb42 2026-12-08 docs(research): record the Theiss storage-grain research for task 307 (no milestone) |
| classification | 308 | .ai/tasks/done/308-optimize-theiss-dashboard-storage-grain_DONE.yaml | status done and a closure block | 61e64972 2026-12-09 perf(dashboards): add the managed ISO-date access path (task 308, no milestone) |
| classification | 310 | .ai/tasks/done/310-show-week-start-dates-on-theiss-weekly-axis_DONE.yaml | status done and a closure block | 500feb4c 2026-12-09 feat(dashboards): week-start dates on the Theiss weekly axis (task 310, no milestone) |
| classification | 311 | .ai/tasks/done/311-research-theiss-series-color-collisions_DONE.yaml | status done and a closure block | d5b3b44e 2026-12-08 docs(research): record the Theiss series-colour research for task 311 (no milestone) |
| classification | 312 | .ai/tasks/done/312-research-theiss-profile-year-request-lifecycle_DONE.yaml | status done and a closure block | 9ae627d2 2026-12-08 docs(research): record the Theiss profile-year request lifecycle for task 312 (no milestone) |
| classification | 313 | .ai/tasks/done/313-research-theiss-weekly-label-geometry_DONE.yaml | status done and a closure block | 09383a1e 2026-12-08 docs(research): record the Theiss weekly-label geometry for task 313 (no milestone) |
| classification | 317 | .ai/tasks/done/317-fix-admitted-duration-truncation_DONE.yaml | status done and a closure block | 077c05ae 2026-12-09 fix(ingestion): keep the admitted execution duration on batch delivery (task 317, PA-ING-06) |
| classification | 318 | .ai/tasks/done/318-cover-container-upload-residence_DONE.yaml | closure block for an already-terminal record | fc0aa701 2026-12-11 fix(tasks): correct documentation and record drift from audit 282 (task 371) |
| classification | 319 | .ai/tasks/done/319-amend-theiss-retained-grain-contract_DONE.yaml | closure block for an already-terminal record | 9dc1163a 2026-12-10 tasks: mark 319-337 done and link them to TRR-01 |
| classification | 320 | .ai/tasks/done/320-replace-managed-graph-uniqueness-invariant_DONE.yaml | closure block for an already-terminal record | f1fc4b27 2026-12-09 320: replace managed graph uniqueness with stored-graph identity |
| classification | 321 | .ai/tasks/done/321-design-mergeable-generic-aggregate-states_DONE.yaml | closure block for an already-terminal record | da90c937 2026-12-10 321: ADR-007 mergeable generic aggregate states |
| classification | 322 | .ai/tasks/done/322-drop-source-channel-from-managed-grain_DONE.yaml | closure block for an already-terminal record | fc1956a3 2026-12-10 322: drop raw channel from the managed grain with a parity harness |
| classification | 323 | .ai/tasks/done/323-reset-and-reimport-theiss-development-data_DONE.yaml | closure block for an already-terminal record | 3edcc96d 2026-12-10 323: reset and re-import the Theiss development data under the amended definition |
| classification | 324 | .ai/tasks/done/324-update-theiss-design-fixture-fingerprints_DONE.yaml | closure block for an already-terminal record | 85c4fe91 2026-12-10 324: align Theiss design fixture and fingerprint constants with the reduced grain |
| classification | 325 | .ai/tasks/done/325-collapse-theiss-base-bar-graphs_DONE.yaml | closure block for an already-terminal record | b3747c9b 2026-12-10 rework 325/326: consumers and helpers for the collapsed binding |
| classification | 326 | .ai/tasks/done/326-dedupe-prepared-templates-per-graph-id_DONE.yaml | closure block for an already-terminal record | b3747c9b 2026-12-10 rework 325/326: consumers and helpers for the collapsed binding |
| classification | 327 | .ai/tasks/done/327-merge-managed-aggregates-additively_DONE.yaml | closure block for an already-terminal record | 458cf4d9 2026-12-10 rework 327/329: classify new server-only enums |
| classification | 328 | .ai/tasks/done/328-detect-append-overlap-at-segment-grain_DONE.yaml | closure block for an already-terminal record | c11dcde7 2026-12-10 rework 328/329: mid-chain migration tests and head pin |
| classification | 329 | .ai/tasks/done/329-expose-three-level-append-overlap-contract_DONE.yaml | closure block for an already-terminal record | e10a1020 2026-12-10 rework 329: load digest in frontend fixtures |
| classification | 330 | .ai/tasks/done/330-prove-batch-publication-idempotency_DONE.yaml | closure block for an already-terminal record | 0d5eb418 2026-12-10 330: prove managed batch publication idempotency |
| classification | 331 | .ai/tasks/done/331-fence-append-detection-under-publication-lock_DONE.yaml | closure block for an already-terminal record | 63226377 2026-12-10 331: fence append detection and merge under the publication lock |
| classification | 332 | .ai/tasks/done/332-keep-reset-and-overwrite-replacement_DONE.yaml | closure block for an already-terminal record | 3dc310a4 2026-12-10 332: keep Reset and OVERWRITE as exact replacement under additive APPEND |
| classification | 333 | .ai/tasks/done/333-review-product-wide-append-consumers_DONE.yaml | closure block for an already-terminal record | b33d74d0 2026-12-10 333: review APPEND consumers and pin managed-versus-legacy merge policy |
| classification | 334 | .ai/tasks/done/334-publish-append-and-grain-contracts_DONE.yaml | closure block for an already-terminal record | 0b905e3d 2026-12-10 rework 319/334: decision-register tuple and overlap docstring |
| classification | 335 | .ai/tasks/done/335-apply-collapsed-theiss-definition_DONE.yaml | closure block for an already-terminal record | fefedfbc 2026-12-10 335: apply the collapsed Theiss definition and assert the expected invalidation |
| classification | 336 | .ai/tasks/done/336-verify-collapsed-graph-and-parity_DONE.yaml | closure block for an already-terminal record | 453419d8 2026-12-10 336: verify the collapsed Theiss graph and chart parity after the reset |
| classification | 337 | .ai/tasks/done/337-verify-managed-append-path_DONE.yaml | closure block for an already-terminal record | 9dc1163a 2026-12-10 tasks: mark 319-337 done and link them to TRR-01 |
| classification | 340 | .ai/tasks/done/340-trace-theiss-category-access-failure_DONE.yaml | status done and a closure block | de0f0b5c 2026-12-10 docs(validation): record TRR-02 batch 340-363 verdict |
| classification | 341 | .ai/tasks/done/341-recover-theiss-report-after-category-query-failure_DONE.yaml | status done and a closure block | fa5b926f 2026-12-10 docs(roadmap): regenerate Now block after TRR-02 batch (340,341,344,345,363) |
| classification | 342 | .ai/tasks/done/342-research-complete-chart-results-and-capacity_DONE.yaml | status done and a closure block | 945ffded 2026-12-10 research: prove two-level joint coverage and provenance for 342 (TRR-02) |
| classification | 343 | .ai/tasks/done/343-guarantee-complete-chart-results-by-default_DONE.yaml | status done and a closure block | 192c0456 2026-12-12 tasks(MAINT-01): mark the delivered queue done |
| classification | 344 | .ai/tasks/done/344-restore-live-theiss-profile-year-switch_DONE.yaml | status done and a closure block | fa5b926f 2026-12-10 docs(roadmap): regenerate Now block after TRR-02 batch (340,341,344,345,363) |
| classification | 345 | .ai/tasks/done/345-separate-theiss-actions-from-filters_DONE.yaml | status done and a closure block | fa5b926f 2026-12-10 docs(roadmap): regenerate Now block after TRR-02 batch (340,341,344,345,363) |
| classification | 346 | .ai/tasks/done/346-trace-dashboard-series-color-collisions_DONE.yaml | status done and a closure block | 2d348f91 2026-12-10 research(dashboards): trace Theiss series colour collisions (task 346, TRR-02) |
| classification | 347 | .ai/tasks/done/347-enforce-distinct-neighboring-chart-series_DONE.yaml | status done and a closure block | d4ea8b2f 2026-12-10 docs(evidence): record the 347/356 batch validation (TRR-02) |
| classification | 348 | .ai/tasks/done/348-research-upload-success-notification-lifecycle_DONE.yaml | closure block for an already-terminal record | e7c082f8 2026-12-10 fix(upload): close TRR-02 rework findings (batch 348-352) |
| classification | 349 | .ai/tasks/done/349-design-observable-managed-upload-stages_DONE.yaml | closure block for an already-terminal record | 103ce674 2026-12-10 plan(TRR-02): add plan 94 and re-render roadmap after tasks 348-349 |
| classification | 350 | .ai/tasks/done/350-publish-measured-managed-upload-stage-progress_DONE.yaml | closure block for an already-terminal record | 0749074e 2026-12-10 feat(ingestion): publish measured managed upload stage progress (task 350, TRR-02) |
| classification | 351 | .ai/tasks/done/351-render-clear-managed-upload-stage-progress_DONE.yaml | closure block for an already-terminal record | d7e8ee73 2026-12-10 feat(upload): render measured managed upload stages (task 351, TRR-02) |
| classification | 352 | .ai/tasks/done/352-correlate-managed-upload-stage-logs_DONE.yaml | closure block for an already-terminal record | e7c082f8 2026-12-10 fix(upload): close TRR-02 rework findings (batch 348-352) |
| classification | 353 | .ai/tasks/done/353-audit-log-and-temporary-file-retention_DONE.yaml | status done and a closure block | fdddeb32 2026-12-11 docs(validation): record the 353/354 batch validation (TRR-02) |
| classification | 354 | .ai/tasks/done/354-bound-log-and-temporary-file-storage_DONE.yaml | status done and a closure block | d00851ea 2026-12-11 fix(storage): format and type the 354 budget helpers (task 354 rework 4, TRR-02) |
| classification | 355 | .ai/tasks/done/355-prove-plotly-weekly-zoom-label-feasibility_DONE.yaml | status done and a closure block | 58a06eb6 2026-12-10 research(dashboards): prove supported Plotly weekly zoom labels (task 355, TRR-02) |
| classification | 356 | .ai/tasks/done/356-adapt-weekly-ticks-to-plotly-zoom_DONE.yaml | status done and a closure block | d4ea8b2f 2026-12-10 docs(evidence): record the 347/356 batch validation (TRR-02) |
| classification | 357 | .ai/tasks/done/357-benchmark-theiss-old-and-new-inputs_DONE.yaml | status done and a closure block | 62b66309 2026-12-10 tasks: restore the 357 done filename to its task stem (TRR-02) |
| classification | 363 | .ai/tasks/done/363-stabilize-managed-filter-option-selection_DONE.yaml | status done and a closure block | 1accafbd 2026-12-10 test(363): make the held-refresh option-row test deterministic (TRR-02) |
| classification | 364 | .ai/tasks/done/364-research-managed-append-duplicate-detection-and-correction-semantics_DONE.yaml | status done and a closure block | c08716d0 2026-12-10 research: close the managed append integrity question with a no-go (364, TRR-01) |
| classification | 366 | .ai/tasks/done/366-managed-append-full-key-duplication-warning_DONE.yaml | status done and a closure block | 41cd01c4 2026-12-11 chore: satisfy the lint gates after the 366 integration rebase (TRR-01) |
| classification | 383 | .ai/tasks/done/383-research-canonical-planning-model_DONE.yaml | status done and a closure block | b3eff308 2026-12-12 research(PWF-01): settle the canonical planning model and its dispositions (383) |
| classification | 384 | .ai/tasks/done/384-add-objective-ledger-and-canonical-model_DONE.yaml | status done and a closure block | ba66092e 2026-12-12 fix(PWF-01): accept YAML merge overrides in the strict loader (384) |
| classification | 385 | .ai/tasks/done/385-document-objective-ownership-and-closure-contract_DONE.yaml | status done and a closure block | 90bd1038 2026-12-12 docs(PWF-01): establish objective ownership, lifecycle and closure contract (385) |
| classification | 386 | .ai/tasks/done/386-implement-shared-readiness-and-integrity_DONE.yaml | status done and a closure block | 8e6a908a 2026-12-12 feat(PWF-01): add one shared readiness, dependency and integrity engine (386) |
| classification | 387 | .ai/tasks/done/387-implement-objective-lifecycle-transitions_DONE.yaml | status done and a closure block | a50c389e 2026-12-12 feat(planning): implement objective lifecycle transitions with recovery (387, PWF-01) |
| classification | 388 | .ai/tasks/done/388-rewrite-plan-tasks-as-canonical-procedure_DONE.yaml | status done and a closure block | 7da5ef93 2026-12-12 docs(PWF-01): make plan-tasks the single canonical planning procedure (388) |
| classification | 392 | .ai/tasks/done/392-generate-living-roadmap-hierarchy_DONE.yaml | status done and a closure block | 5ae53ef8 2026-12-12 feat(PWF-01): generate the living roadmap hierarchy and dependency graphs (392) |
| retrofit | 303 | .ai/tasks/done/303-investigate-theiss-partial-metric-coverage_DONE.yaml | research_verdict no-go; 3 report findings (group) | .ai/research/303-theiss-partial-metric-coverage.md section 8 and 8.1 |
| retrofit | 307 | .ai/tasks/done/307-research-theiss-dashboard-storage-grain_DONE.yaml | research_verdict go-with-changes; 7 report findings (group) | .ai/research/307-theiss-dashboard-storage-grain.md section 9, 7.1 and 6.3 |
| retrofit | 311 | .ai/tasks/done/311-research-theiss-series-color-collisions_DONE.yaml | research_verdict go-with-changes; 5 report findings (group) | .ai/research/311-theiss-series-color-collisions.md section 8 (W1-W5) |
| retrofit | 312 | .ai/tasks/done/312-research-theiss-profile-year-request-lifecycle_DONE.yaml | research_verdict go-with-changes; 7 report findings (table) | .ai/research/312-theiss-profile-year-request-lifecycle.md section 6 |
| retrofit | 313 | .ai/tasks/done/313-research-theiss-weekly-label-geometry_DONE.yaml | research_verdict go-with-changes; 1 report findings (group) | .ai/research/313-theiss-weekly-label-geometry.md section 12 |
| retrofit | 340 | .ai/tasks/done/340-trace-theiss-category-access-failure_DONE.yaml | research_verdict go-with-changes; 6 report findings (group) | .ai/research/340-theiss-category-access-failure.md section 8 |
| retrofit | 342 | .ai/tasks/done/342-research-complete-chart-results-and-capacity_DONE.yaml | research_verdict go-with-changes; 17 report findings (group) | .ai/research/342-complete-chart-results-and-capacity.md section Revision 3, 5.2, 5.3, 4.4 |
| retrofit | 346 | .ai/tasks/done/346-trace-dashboard-series-color-collisions_DONE.yaml | research_verdict go-with-changes; 8 report findings (group) | .ai/research/346-dashboard-series-color-collisions.md section line 10 and 2.1-2.4 |
| retrofit | 348 | .ai/tasks/done/348-research-upload-success-notification-lifecycle_DONE.yaml | research_verdict go-with-changes; 3 report findings (group) | .ai/research/348-upload-success-notification-lifecycle.md section 6 and 7 |
| retrofit | 349 | .ai/tasks/done/349-design-observable-managed-upload-stages_DONE.yaml | research_verdict go-with-changes; 8 report findings (group) | .ai/research/349-managed-upload-stage-reporting.md section 10 |
| retrofit | 353 | .ai/tasks/done/353-audit-log-and-temporary-file-retention_DONE.yaml | research_verdict go-with-changes; 3 report findings (group) | .ai/research/353-log-and-temporary-file-retention.md section 0, 4 and 9 |
| retrofit | 355 | .ai/tasks/done/355-prove-plotly-weekly-zoom-label-feasibility_DONE.yaml | research_verdict go; 1 report findings (group) | .ai/research/355-plotly-weekly-zoom-labels.md section 7 |
| retrofit | 364 | .ai/tasks/done/364-research-managed-append-duplicate-detection-and-correction-semantics_DONE.yaml | research_verdict no-go; 12 report findings (table) | .ai/research/364-managed-append-duplicate-detection-and-correction-semantics.md section 6.1 and 6.2 |
| retrofit | 383 | .ai/tasks/done/383-research-canonical-planning-model_DONE.yaml | research_verdict go-with-changes; 65 report findings (table) | .ai/research/383-planning-workflow-model.md section 3 |
| membership | 208 | .ai/tasks/done/208-add-repeatable-dependency-and-image-scans_DONE.yaml | objective OBJ-005 from M03 | roadmap_milestone M03 |
| membership | 209 | .ai/tasks/done/209-configure-renovate-update-proposals_DONE.yaml | objective OBJ-005 from M03 | roadmap_milestone M03 |
| membership | 210 | .ai/tasks/todo/210-wire-dependency-checks-tests-and-release-gate-into-ci.yaml | objective OBJ-005 from M03 | roadmap_milestone M03 |
| membership | 216 | .ai/tasks/todo/216-verify-theiss-dashboard-read-and-filter-changes.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 248 | .ai/tasks/done/248-prepare-github-actions-pr-checks_DONE.yaml | objective OBJ-005 from M03 | roadmap_milestone M03 |
| membership | 251 | .ai/tasks/done/251-add-read-only-dependency-maintenance-workflow_DONE.yaml | objective OBJ-005 from M03 | roadmap_milestone M03 |
| membership | 252 | .ai/tasks/todo/252-qualify-release-images-and-rollback.yaml | objective OBJ-005 from M03 | roadmap_milestone M03 |
| membership | 259 | .ai/tasks/done/259-type-processing-failures-at-source_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 260 | .ai/tasks/done/260-map-typed-failures-at-boundaries_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 261 | .ai/tasks/done/261-infer-yoy-entity-from-declared-groupby_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 262 | .ai/tasks/done/262-validate-graph-grain-before-persistence_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 263 | .ai/tasks/done/263-rebuild-filter-vocabulary-unconditionally_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 264 | .ai/tasks/done/264-guard-append-measure-key-contract_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 265 | .ai/tasks/done/265-unify-numeric-dimension-identity_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 266 | .ai/tasks/done/266-repair-legacy-numeric-dimension-data_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 267 | .ai/tasks/done/267-derive-deterministic-legacy-job-identity_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 268 | .ai/tasks/done/268-compensate-definite-legacy-acceptance-refusal_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 269 | .ai/tasks/done/269-claim-queued-row-conditionally-in-worker_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 270 | .ai/tasks/done/270-settle-legacy-delivery-by-cohort_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 271 | .ai/tasks/done/271-verify-legacy-delivery-lifecycle_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 272 | .ai/tasks/done/272-correct-operator-processing-docs_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 273 | .ai/tasks/done/273-publish-upload-storage-unavailable-contract_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 274 | .ai/tasks/done/274-add-staging-volume-guard-and-reserve_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 275 | .ai/tasks/done/275-enforce-legacy-upload-capacity_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 276 | .ai/tasks/done/276-serialize-batch-locks-with-locator-stripes_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 277 | .ai/tasks/done/277-retire-batch-locks-with-bounded-pass_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 278 | .ai/tasks/done/278-enforce-managed-and-worker-capacity_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 279 | .ai/tasks/done/279-resolve-upload-residence-under-configured-root_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 280 | .ai/tasks/done/280-align-staging-residence-config-and-docs_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 281 | .ai/tasks/done/281-publish-capacity-and-lock-operability_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 282 | .ai/tasks/todo/282-validate-joint-ingestion-release.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 283 | .ai/tasks/done/283-move-cleanup-sweep-to-configured-residence_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 284 | .ai/tasks/done/284-document-legacy-delivery-lifecycle_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 287 | .ai/tasks/done/287-retire-legacy-credential-get_DONE.yaml | objective OBJ-004 from IA-01 | roadmap_milestone IA-01 |
| membership | 289 | .ai/tasks/done/289-classify-dashboard-access-check-faults_DONE.yaml | objective OBJ-004 from IA-01 | roadmap_milestone IA-01 |
| membership | 290 | .ai/tasks/done/290-restore-permission-denied-on-layout-role-denials_DONE.yaml | objective OBJ-004 from IA-01 | roadmap_milestone IA-01 |
| membership | 291 | .ai/tasks/done/291-keep-integer-and-float-dimension-categories-distinct_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 293 | .ai/tasks/done/293-reconcile-ingestion-queue-with-acceptance-record_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 294 | .ai/tasks/done/294-enforce-positive-staging-reserve-in-guarded-tiers_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 295 | .ai/tasks/done/295-enforce-multipart-spool-parser-slots-at-admission_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 296 | .ai/tasks/done/296-type-repository-port-and-centralise-lock-refusal_DONE.yaml | objective OBJ-004 from IA-01 | roadmap_milestone IA-01 |
| membership | 297 | .ai/tasks/done/297-converge-ingestion-write-path-mechanisms_DONE.yaml | objective OBJ-002 from PA-ING-05 | roadmap_milestone PA-ING-05 |
| membership | 309 | .ai/tasks/todo/309-verify-theiss-dashboard-storage-grain.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 314 | .ai/tasks/todo/314-verify-theiss-series-colors.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 315 | .ai/tasks/todo/315-verify-theiss-profile-year-request-scope.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 316 | .ai/tasks/todo/316-verify-theiss-week-start-date-labels.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 317 | .ai/tasks/done/317-fix-admitted-duration-truncation_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 318 | .ai/tasks/done/318-cover-container-upload-residence_DONE.yaml | objective OBJ-003 from PA-ING-06 | roadmap_milestone PA-ING-06 |
| membership | 319 | .ai/tasks/done/319-amend-theiss-retained-grain-contract_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 320 | .ai/tasks/done/320-replace-managed-graph-uniqueness-invariant_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 321 | .ai/tasks/done/321-design-mergeable-generic-aggregate-states_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 322 | .ai/tasks/done/322-drop-source-channel-from-managed-grain_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 323 | .ai/tasks/done/323-reset-and-reimport-theiss-development-data_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 324 | .ai/tasks/done/324-update-theiss-design-fixture-fingerprints_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 325 | .ai/tasks/done/325-collapse-theiss-base-bar-graphs_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 326 | .ai/tasks/done/326-dedupe-prepared-templates-per-graph-id_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 327 | .ai/tasks/done/327-merge-managed-aggregates-additively_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 328 | .ai/tasks/done/328-detect-append-overlap-at-segment-grain_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 329 | .ai/tasks/done/329-expose-three-level-append-overlap-contract_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 330 | .ai/tasks/done/330-prove-batch-publication-idempotency_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 331 | .ai/tasks/done/331-fence-append-detection-under-publication-lock_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 332 | .ai/tasks/done/332-keep-reset-and-overwrite-replacement_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 333 | .ai/tasks/done/333-review-product-wide-append-consumers_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 334 | .ai/tasks/done/334-publish-append-and-grain-contracts_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 335 | .ai/tasks/done/335-apply-collapsed-theiss-definition_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 336 | .ai/tasks/done/336-verify-collapsed-graph-and-parity_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 337 | .ai/tasks/done/337-verify-managed-append-path_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 338 | .ai/tasks/todo/338-agree-generic-mergeable-state-design-and-decompose.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 339 | .ai/tasks/todo/339-decide-aggregated-dims-gin-index-necessity.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 340 | .ai/tasks/done/340-trace-theiss-category-access-failure_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 341 | .ai/tasks/done/341-recover-theiss-report-after-category-query-failure_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 342 | .ai/tasks/done/342-research-complete-chart-results-and-capacity_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 343 | .ai/tasks/done/343-guarantee-complete-chart-results-by-default_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 344 | .ai/tasks/done/344-restore-live-theiss-profile-year-switch_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 345 | .ai/tasks/done/345-separate-theiss-actions-from-filters_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 346 | .ai/tasks/done/346-trace-dashboard-series-color-collisions_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 347 | .ai/tasks/done/347-enforce-distinct-neighboring-chart-series_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 348 | .ai/tasks/done/348-research-upload-success-notification-lifecycle_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 349 | .ai/tasks/done/349-design-observable-managed-upload-stages_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 350 | .ai/tasks/done/350-publish-measured-managed-upload-stage-progress_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 351 | .ai/tasks/done/351-render-clear-managed-upload-stage-progress_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 352 | .ai/tasks/done/352-correlate-managed-upload-stage-logs_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 353 | .ai/tasks/done/353-audit-log-and-temporary-file-retention_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 354 | .ai/tasks/done/354-bound-log-and-temporary-file-storage_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 355 | .ai/tasks/done/355-prove-plotly-weekly-zoom-label-feasibility_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 356 | .ai/tasks/done/356-adapt-weekly-ticks-to-plotly-zoom_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 357 | .ai/tasks/done/357-benchmark-theiss-old-and-new-inputs_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 358 | .ai/tasks/todo/358-verify-theiss-category-query-recovery.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 359 | .ai/tasks/todo/359-verify-upload-progress-and-logs.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 360 | .ai/tasks/todo/360-verify-theiss-input-performance-campaign.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 361 | .ai/tasks/todo/361-verify-log-and-temporary-file-retention.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 362 | .ai/tasks/todo/362-verify-chart-completeness-and-volume-limits.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 363 | .ai/tasks/done/363-stabilize-managed-filter-option-selection_DONE.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 364 | .ai/tasks/done/364-research-managed-append-duplicate-detection-and-correction-semantics_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 365 | .ai/tasks/todo/365-remediate-managed-read-path-capacity.yaml | objective [OBJ-007, OBJ-011] from TRR-02 | roadmap_milestone TRR-02 |
| membership | 366 | .ai/tasks/done/366-managed-append-full-key-duplication-warning_DONE.yaml | objective OBJ-006 from TRR-01 | roadmap_milestone TRR-01 |
| membership | 368 | .ai/tasks/todo/368-implement-managed-upload-success-notification-lifecycle.yaml | objective OBJ-007 from TRR-02 | roadmap_milestone TRR-02 |
| membership | 369 | .ai/tasks/todo/369-isolate-chart-rendering-from-draft-filter-state.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 370 | .ai/tasks/todo/370-make-observed-date-bounds-index-supported.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 371 | .ai/tasks/todo/371-key-option-context-by-row-predicate-identity.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 372 | .ai/tasks/todo/372-declare-uncomputed-coverage-on-options-only-reads.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 373 | .ai/tasks/todo/373-establish-per-control-authoritative-validity.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 374 | .ai/tasks/todo/374-declare-filter-dependencies-and-gate-apply-on-evidence.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 375 | .ai/tasks/todo/375-audit-dashboard-template-compliance.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 376 | .ai/tasks/todo/376-remediate-dashboard-template-compliance-gaps.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 377 | .ai/tasks/todo/377-protect-frontend-interaction-contract.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 378 | .ai/tasks/todo/378-protect-option-read-contract-and-benchmark.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 379 | .ai/tasks/todo/379-document-dashboard-interaction-standard.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 380 | .ai/tasks/todo/380-document-managed-query-interaction-contract.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 381 | .ai/tasks/todo/381-document-dashboard-template-authoring-guidance.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| membership | 382 | .ai/tasks/todo/382-verify-integrated-interaction-and-performance.yaml | objective OBJ-008 from DAI-01 | roadmap_milestone DAI-01 |
| retention | 383 disposition table | docs/roadmap/archive/2026.md | 65 rows retained as durable evidence | report section 3 at fc01ec46 |

## 3. Classified `done/` records

| Record | Change | Git evidence |
| --- | --- | --- |
| 209 | closure block for an already-terminal record | 592194d8 2026-12-03 docs(ai): accept dependency tasks 207-209 and add nginx image qualification |
| 248 | closure block for an already-terminal record | d7ff8516 2026-12-05 docs(ai): record integrated batch 85 review and task dispositions |
| 253 | closure block for an already-terminal record | a51d01af 2026-12-09 docs(ai): close task 253 worktree lifecycle verification |
| 259 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 260 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 261 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 262 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 263 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 264 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 265 | closure block for an already-terminal record | a708adb4 2026-12-09 docs(ingestion): remove residual legacy-repair instructions after 266 cancellation |
| 266 | closure block for an already-terminal record | f026d3ec 2026-12-09 test(storage): retire stale task 266 references in dimension-identity docstrings |
| 267 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 268 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 269 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 270 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 271 | status done and a closure block | fc0aa701 2026-12-11 fix(tasks): correct documentation and record drift from audit 282 (task 371) |
| 272 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 273 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 274 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 275 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 276 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 277 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 278 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 279 | closure block for an already-terminal record | 3b67b89d 2026-12-09 chore(tasks): correct the done/279 record and re-author task 293 (PA-ING-06) |
| 280 | closure block for an already-terminal record | d1de95f4 2026-12-09 docs(plans): correct the B18 blocker set and plan 86 historical rows |
| 281 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 283 | closure block for an already-terminal record | d1de95f4 2026-12-09 docs(plans): correct the B18 blocker set and plan 86 historical rows |
| 284 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 285 | status done and a closure block | 2868b4e5 2026-12-08 fix(worktree): tie purge proof to source content for task 285 (no milestone) |
| 286 | closure block for an already-terminal record | 949c45d3 2026-12-09 docs(worktree): record verified removal semantics and close 254-257 PENDING items (task 286) |
| 287 | status done and a closure block | 0b3390d7 2026-12-09 feat(api): retire the credential-bearing temp-password GET (task 287, IA-01) |
| 288 | status done and a closure block | ce0c80be 2026-12-09 fix(client): scope dashboard and data caches to the authenticated session (task 288, no milestone) |
| 289 | status done and a closure block | 45309815 2026-12-09 fix(api): classify dashboard access-check faults at the API boundary (task 289, IA-01) |
| 290 | status done and a closure block | 8bfd6626 2026-12-09 fix(tooling): classify the layout admin gate in the API inventory (task 290, IA-01) |
| 291 | closure block for an already-terminal record | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 292 | status done and a closure block | 5f760e52 2026-12-09 fix(dashboards): reset the standalone filter state per dashboard id (task 292, no milestone) |
| 293 | closure block for an already-terminal record | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 294 | status done and a closure block | 21d5c8ed 2026-12-08 feat(config): enforce a positive staging reserve in guarded tiers (294, PA-ING-06) |
| 295 | status done and a closure block | 873d3343 2026-12-08 feat(ingestion): enforce the multipart parser-slot bound at admission (task 295, PA-ING-06) |
| 296 | status done and a closure block | c3fd81b9 2026-12-09 style(identity): apply ruff format to the task 296 typing edits (task 296, IA-01) |
| 297 | status done and a closure block | 1e176074 2026-12-09 docs(tasks): reconcile ingestion queue with acceptance record |
| 298 | status done and a closure block | d2002c15 2026-12-09 fix(client): align failure classification and clean the chart and log surfaces (task 298, no milestone) |
| 299 | status done and a closure block | 6ae438bf 2026-12-09 docs(spec): reconcile the issuer statement, the auth flow and register D-05-J (task 299, no milestone) |
| 300 | status done and a closure block | 7527861c 2026-12-08 test(boundaries): reconcile admission evidence for task 300 (no milestone) |
| 301 | status done and a closure block | 4971141d 2026-12-08 fix(dashboards): move Theiss V2 action row above filters (task 301, no milestone) |
| 302 | status done and a closure block | b794f08a 2026-12-09 fix(dashboards): neighbour-aware series colours for Theiss V2 (task 302, no milestone) |
| 303 | status done and a closure block | 86e1f360 2026-12-08 docs(research): record the Theiss G01 coverage no-go for task 303 (no milestone) |
| 306 | status done and a closure block | 1942a07e 2026-12-09 docs(ai): record the Theiss validation and align the 306 architecture notes (no milestone) |
| 307 | status done and a closure block | f4a8eb42 2026-12-08 docs(research): record the Theiss storage-grain research for task 307 (no milestone) |
| 308 | status done and a closure block | 61e64972 2026-12-09 perf(dashboards): add the managed ISO-date access path (task 308, no milestone) |
| 310 | status done and a closure block | 500feb4c 2026-12-09 feat(dashboards): week-start dates on the Theiss weekly axis (task 310, no milestone) |
| 311 | status done and a closure block | d5b3b44e 2026-12-08 docs(research): record the Theiss series-colour research for task 311 (no milestone) |
| 312 | status done and a closure block | 9ae627d2 2026-12-08 docs(research): record the Theiss profile-year request lifecycle for task 312 (no milestone) |
| 313 | status done and a closure block | 09383a1e 2026-12-08 docs(research): record the Theiss weekly-label geometry for task 313 (no milestone) |
| 317 | status done and a closure block | 077c05ae 2026-12-09 fix(ingestion): keep the admitted execution duration on batch delivery (task 317, PA-ING-06) |
| 318 | closure block for an already-terminal record | fc0aa701 2026-12-11 fix(tasks): correct documentation and record drift from audit 282 (task 371) |
| 319 | closure block for an already-terminal record | 9dc1163a 2026-12-10 tasks: mark 319-337 done and link them to TRR-01 |
| 320 | closure block for an already-terminal record | f1fc4b27 2026-12-09 320: replace managed graph uniqueness with stored-graph identity |
| 321 | closure block for an already-terminal record | da90c937 2026-12-10 321: ADR-007 mergeable generic aggregate states |
| 322 | closure block for an already-terminal record | fc1956a3 2026-12-10 322: drop raw channel from the managed grain with a parity harness |
| 323 | closure block for an already-terminal record | 3edcc96d 2026-12-10 323: reset and re-import the Theiss development data under the amended definition |
| 324 | closure block for an already-terminal record | 85c4fe91 2026-12-10 324: align Theiss design fixture and fingerprint constants with the reduced grain |
| 325 | closure block for an already-terminal record | b3747c9b 2026-12-10 rework 325/326: consumers and helpers for the collapsed binding |
| 326 | closure block for an already-terminal record | b3747c9b 2026-12-10 rework 325/326: consumers and helpers for the collapsed binding |
| 327 | closure block for an already-terminal record | 458cf4d9 2026-12-10 rework 327/329: classify new server-only enums |
| 328 | closure block for an already-terminal record | c11dcde7 2026-12-10 rework 328/329: mid-chain migration tests and head pin |
| 329 | closure block for an already-terminal record | e10a1020 2026-12-10 rework 329: load digest in frontend fixtures |
| 330 | closure block for an already-terminal record | 0d5eb418 2026-12-10 330: prove managed batch publication idempotency |
| 331 | closure block for an already-terminal record | 63226377 2026-12-10 331: fence append detection and merge under the publication lock |
| 332 | closure block for an already-terminal record | 3dc310a4 2026-12-10 332: keep Reset and OVERWRITE as exact replacement under additive APPEND |
| 333 | closure block for an already-terminal record | b33d74d0 2026-12-10 333: review APPEND consumers and pin managed-versus-legacy merge policy |
| 334 | closure block for an already-terminal record | 0b905e3d 2026-12-10 rework 319/334: decision-register tuple and overlap docstring |
| 335 | closure block for an already-terminal record | fefedfbc 2026-12-10 335: apply the collapsed Theiss definition and assert the expected invalidation |
| 336 | closure block for an already-terminal record | 453419d8 2026-12-10 336: verify the collapsed Theiss graph and chart parity after the reset |
| 337 | closure block for an already-terminal record | 9dc1163a 2026-12-10 tasks: mark 319-337 done and link them to TRR-01 |
| 340 | status done and a closure block | de0f0b5c 2026-12-10 docs(validation): record TRR-02 batch 340-363 verdict |
| 341 | status done and a closure block | fa5b926f 2026-12-10 docs(roadmap): regenerate Now block after TRR-02 batch (340,341,344,345,363) |
| 342 | status done and a closure block | 945ffded 2026-12-10 research: prove two-level joint coverage and provenance for 342 (TRR-02) |
| 343 | status done and a closure block | 192c0456 2026-12-12 tasks(MAINT-01): mark the delivered queue done |
| 344 | status done and a closure block | fa5b926f 2026-12-10 docs(roadmap): regenerate Now block after TRR-02 batch (340,341,344,345,363) |
| 345 | status done and a closure block | fa5b926f 2026-12-10 docs(roadmap): regenerate Now block after TRR-02 batch (340,341,344,345,363) |
| 346 | status done and a closure block | 2d348f91 2026-12-10 research(dashboards): trace Theiss series colour collisions (task 346, TRR-02) |
| 347 | status done and a closure block | d4ea8b2f 2026-12-10 docs(evidence): record the 347/356 batch validation (TRR-02) |
| 348 | closure block for an already-terminal record | e7c082f8 2026-12-10 fix(upload): close TRR-02 rework findings (batch 348-352) |
| 349 | closure block for an already-terminal record | 103ce674 2026-12-10 plan(TRR-02): add plan 94 and re-render roadmap after tasks 348-349 |
| 350 | closure block for an already-terminal record | 0749074e 2026-12-10 feat(ingestion): publish measured managed upload stage progress (task 350, TRR-02) |
| 351 | closure block for an already-terminal record | d7e8ee73 2026-12-10 feat(upload): render measured managed upload stages (task 351, TRR-02) |
| 352 | closure block for an already-terminal record | e7c082f8 2026-12-10 fix(upload): close TRR-02 rework findings (batch 348-352) |
| 353 | status done and a closure block | fdddeb32 2026-12-11 docs(validation): record the 353/354 batch validation (TRR-02) |
| 354 | status done and a closure block | d00851ea 2026-12-11 fix(storage): format and type the 354 budget helpers (task 354 rework 4, TRR-02) |
| 355 | status done and a closure block | 58a06eb6 2026-12-10 research(dashboards): prove supported Plotly weekly zoom labels (task 355, TRR-02) |
| 356 | status done and a closure block | d4ea8b2f 2026-12-10 docs(evidence): record the 347/356 batch validation (TRR-02) |
| 357 | status done and a closure block | 62b66309 2026-12-10 tasks: restore the 357 done filename to its task stem (TRR-02) |
| 363 | status done and a closure block | 1accafbd 2026-12-10 test(363): make the held-refresh option-row test deterministic (TRR-02) |
| 364 | status done and a closure block | c08716d0 2026-12-10 research: close the managed append integrity question with a no-go (364, TRR-01) |
| 366 | status done and a closure block | 41cd01c4 2026-12-11 chore: satisfy the lint gates after the 366 integration rebase (TRR-01) |
| 383 | status done and a closure block | b3eff308 2026-12-12 research(PWF-01): settle the canonical planning model and its dispositions (383) |
| 384 | status done and a closure block | ba66092e 2026-12-12 fix(PWF-01): accept YAML merge overrides in the strict loader (384) |
| 385 | status done and a closure block | 90bd1038 2026-12-12 docs(PWF-01): establish objective ownership, lifecycle and closure contract (385) |
| 386 | status done and a closure block | 8e6a908a 2026-12-12 feat(PWF-01): add one shared readiness, dependency and integrity engine (386) |
| 387 | status done and a closure block | a50c389e 2026-12-12 feat(planning): implement objective lifecycle transitions with recovery (387, PWF-01) |
| 388 | status done and a closure block | 7da5ef93 2026-12-12 docs(PWF-01): make plan-tasks the single canonical planning procedure (388) |
| 392 | status done and a closure block | 5ae53ef8 2026-12-12 feat(PWF-01): generate the living roadmap hierarchy and dependency graphs (392) |

## 4. Unverified set

| Record | Kind | Path | Reason | Owner |
| --- | --- | --- | --- | --- |
| 028 | unverified-legacy | .ai/tasks/done/028-apply-approved-import-bounds_DONE.yaml | no commit names this id and holds the record in its tree | maintainer |
| 106 | unverified-legacy | .ai/tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml | no commit names this id and holds the record in its tree | maintainer |
| 154 | unverified-legacy | .ai/tasks/done/154-apply-approved-b07-query-capacity_DONE.yaml | no commit names this id and holds the record in its tree | maintainer |
| 187 | unverified-legacy | .ai/tasks/done/187-verify-ingestion-fast-paths-adoption_DONE.yaml | the latest commit naming it, 192c0456 ('tasks(MAINT-01): mark the delivered queue done'), records it as an unfinished residue with an unmet criterion; no later commit names it | maintainer |
| 208 | unverified-legacy | .ai/tasks/done/208-add-repeatable-dependency-and-image-scans_DONE.yaml | no commit names this id and holds the record in its tree | maintainer |
| 251 | unverified-legacy | .ai/tasks/done/251-add-read-only-dependency-maintenance-workflow_DONE.yaml | the latest commit naming it, 192c0456 ('tasks(MAINT-01): mark the delivered queue done'), records it as an unfinished residue with an unmet criterion; no later commit names it | maintainer |
| 321 | unverified-legacy | .ai/tasks/done/321-design-mergeable-generic-aggregate-states_DONE.yaml | explicit unknown: its report was gitignored scratch (`.ai/tmp/theiss-row-reduction/append-additive-merge.md`), deleted with the batch; no revision holds it and the record's `source_reference` no longer resolves; who must supply it: 395 records it as unresolved evidence; only a re-derivation by its consumer (338) could replace it | maintainer |
| 357 | unverified-legacy | .ai/tasks/done/357-benchmark-theiss-old-and-new-inputs_DONE.yaml | explicit unknown: the report is present and carries measurements, but it never states a gate verdict: section 0 says 'derived, not yet a verdict' and section 14 reports where the time goes; who must supply it: the record's owner or the maintainer, if a verdict is wanted at all | maintainer |
| 375 | unverified-legacy | .ai/tasks/todo/375-audit-dashboard-template-compliance.yaml | explicit unknown: no report exists; its `source_reference` is the decision register and its type is research, so the record itself is the only artifact; who must supply it: the record stays open; its audit output is the report if it produces one | maintainer |

An unproven record is never terminalised from a filename, a plan or a
missing report. It keeps its visible non-terminal marker and is owned by
`maintainer`.

## 5. Research retrofit

| Record | Report | Section | Verdict | Findings | Mode | State |
| --- | --- | --- | --- | --- | --- | --- |
| 303 | `.ai/research/303-theiss-partial-metric-coverage.md` | 8 and 8.1 | no-go | 3 | group | retrofitted |
| 307 | `.ai/research/307-theiss-dashboard-storage-grain.md` | 9, 7.1 and 6.3 | go-with-changes | 7 | group | retrofitted |
| 311 | `.ai/research/311-theiss-series-color-collisions.md` | 8 (W1-W5) | go-with-changes | 5 | group | retrofitted |
| 312 | `.ai/research/312-theiss-profile-year-request-lifecycle.md` | 6 | go-with-changes | 7 | table | retrofitted |
| 313 | `.ai/research/313-theiss-weekly-label-geometry.md` | 12 | go-with-changes | 1 | group | retrofitted |
| 340 | `.ai/research/340-theiss-category-access-failure.md` | 8 | go-with-changes | 6 | group | retrofitted |
| 342 | `.ai/research/342-complete-chart-results-and-capacity.md` | Revision 3, 5.2, 5.3, 4.4 | go-with-changes | 17 | group | retrofitted |
| 346 | `.ai/research/346-dashboard-series-color-collisions.md` | line 10 and 2.1-2.4 | go-with-changes | 8 | group | retrofitted |
| 348 | `.ai/research/348-upload-success-notification-lifecycle.md` | 6 and 7 | go-with-changes | 3 | group | retrofitted |
| 349 | `.ai/research/349-managed-upload-stage-reporting.md` | 10 | go-with-changes | 8 | group | retrofitted |
| 353 | `.ai/research/353-log-and-temporary-file-retention.md` | 0, 4 and 9 | go-with-changes | 3 | group | retrofitted |
| 355 | `.ai/research/355-plotly-weekly-zoom-labels.md` | 7 | go | 1 | group | retrofitted |
| 364 | `.ai/research/364-managed-append-duplicate-detection-and-correction-semantics.md` | 6.1 and 6.2 | no-go | 12 | table | retrofitted |
| 383 | `.ai/research/383-planning-workflow-model.md` | 3 | go-with-changes | 65 | table | retrofitted |

### Explicit unknown

| Record | Why no verdict can be recorded | Owner |
| --- | --- | --- |
| 321 | explicit unknown: its report was gitignored scratch (`.ai/tmp/theiss-row-reduction/append-additive-merge.md`), deleted with the batch; no revision holds it and the record's `source_reference` no longer resolves; who must supply it: 395 records it as unresolved evidence; only a re-derivation by its consumer (338) could replace it | maintainer |
| 357 | explicit unknown: the report is present and carries measurements, but it never states a gate verdict: section 0 says 'derived, not yet a verdict' and section 14 reports where the time goes; who must supply it: the record's owner or the maintainer, if a verdict is wanted at all | maintainer |
| 375 | explicit unknown: no report exists; its `source_reference` is the decision register and its type is research, so the record itself is the only artifact; who must supply it: the record stays open; its audit output is the report if it produces one | maintainer |

## 6. Mapping validations

The ledger and the retrofit values were validated against the reports. A row
below is a disagreement the migration reports, never repairs.

| Record | Planner's mapping | Observed at this revision | Owner |
| --- | --- | --- | --- |
| 313 | absent from the Planner's retrofit list | retrofitted as go-with-changes from .ai/research/313-theiss-weekly-label-geometry.md | tech-lead |
| 342 | 19 dispositions | 17 enumerated in the report | maintainer |
| 355 | 4 dispositions | 1 enumerated in the report | maintainer |
| 364 | research_verdict go-with-changes | the report states no-go | tech-lead |

### Objective ledger checks

| Check | Result | Detail |
| --- | --- | --- |
| every objective names a registered milestone | pass | 13 objectives resolve |
| every active milestone objective has a continuation or ready work | pass | all resolve |
| every planned task objective exists in the ledger | pass | no dangling objective |
| every non-active objective carries a disposition | pass | all disposed |

## 7. Membership writes

| Objective | Tasks written |
| --- | --- |
| OBJ-002 | 259, 260, 261, 262, 263, 264, 265, 266, 267, 268, 269, 270, 271, 272, 284, 291, 297 |
| OBJ-003 | 273, 274, 275, 276, 277, 278, 279, 280, 281, 282, 283, 293, 294, 295, 317, 318 |
| OBJ-004 | 287, 289, 290, 296 |
| OBJ-005 | 208, 209, 210, 248, 251, 252 |
| OBJ-006 | 319, 320, 321, 322, 323, 324, 325, 326, 327, 328, 329, 330, 331, 332, 333, 334, 335, 336, 337, 338, 339, 364, 366 |
| OBJ-007 | 216, 309, 314, 315, 316, 340, 341, 342, 343, 344, 345, 346, 347, 348, 349, 350, 351, 352, 353, 354, 355, 356, 357, 358, 359, 360, 361, 362, 363, 368 |
| OBJ-008 | 369, 370, 371, 372, 373, 374, 375, 376, 377, 378, 379, 380, 381, 382 |
| [OBJ-007, OBJ-011] | 365 |

`365` is the only task with two objectives (`OBJ-007` and `OBJ-011`);
every other task names its milestone's objective. Tasks already carrying
`objective: OBJ-001` are left alone. The write is what turns the four
stored-free continuations into derived ready work.

## 8. Milestone claims that contradict their prose

| Subject | Detail | Owner |
| --- | --- | --- |
| 309 (open) | claims `TRR-02` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 319 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 320 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 321 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 322 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 323 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 324 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 325 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 326 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 327 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 328 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 329 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 330 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 331 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 332 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 333 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 334 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 335 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 336 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 337 (closed) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 338 (open) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |
| 339 (open) | claims `TRR-01` while its description says the work is outside the current roadmap milestones; neither the claim nor the prose is rewritten | maintainer |

### Dangling dependency references

| Subject | Detail | Owner |
| --- | --- | --- |
| 028 -> 098 | is neither a task in either queue nor a retired id with an archive receipt | maintainer |
| 106 -> 105 | is neither a task in either queue nor a retired id with an archive receipt | maintainer |
| 154 -> 153 | is neither a task in either queue nor a retired id with an archive receipt | maintainer |
| 187 -> 186 | is neither a task in either queue nor a retired id with an archive receipt | maintainer |
| 210 -> 234 | is neither a task in either queue nor a retired id with an archive receipt | maintainer |
| 216 -> 214 | is neither a task in either queue nor a retired id with an archive receipt | maintainer |
| 216 -> 215 | is neither a task in either queue nor a retired id with an archive receipt | maintainer |

### Zero-open milestones

| Subject | Detail | Owner |
| --- | --- | --- |
| PA-ING-05 | in-progress with zero open tasks; the next step is OBJ-002's acceptance_gate owned by tech-lead; the milestone status is not touched | tech-lead |
| IA-01 | in-progress with zero open tasks; the next step is OBJ-004's acceptance_gate owned by tech-lead; the milestone status is not touched | tech-lead |

### Unresolvable source references

| Subject | Detail | Owner |
| --- | --- | --- |
| 106 | `.ai/audit/tests/08-test-improvement-plan.md` - absent report at this revision; the original value is preserved | maintainer |
| 187 | `.ai/audit/pipeline_report_02.md` - absent report at this revision; the original value is preserved | maintainer |
| 318 | `.ai/tasks/todo/282-validate-joint-ingestion-release.yaml (pass criteria and ownership, G282-01); .ai/plans/88-identity-access-and-client-closeout.md (risk table, task 282 row, resolution owner); .ai/tasks/done/295-enforce-multipart-spool-parser-slots-at-admission_DONE.yaml (out_of_scope residual note, G282-01)` - three paths in one string; none resolves as written; the original value is preserved | maintainer |
| 319 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 320 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 321 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 322 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 323 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 324 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 325 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 326 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 327 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 328 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 329 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 330 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 331 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 332 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 333 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 334 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 335 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 336 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 337 | `.ai/tmp/theiss-row-reduction/append-additive-merge.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 339 | `.ai/tmp/theiss-row-reduction/direction.md` - deleted scratch; `.ai/tmp` is gitignored and no revision holds it; the original value is preserved | maintainer |
| 376 | `.ai/audit/18-dashboard-template-compliance.md` - absent report at this revision; the original value is preserved | maintainer |

### Orphan research reports

| Subject | Detail | Owner |
| --- | --- | --- |
| .ai/research/197-processing-log-retention-policy.md | retained: the log retention policy this report states is superseded by 353's audit; the report stays the only record of the earlier policy | maintainer |
| .ai/research/207-dependency-and-toolchain-compatibility.md | routed to M03 (OBJ-005) and the 208/209 scanner policy; the five sub-artifacts stay beside it | tech-lead |
| .ai/research/214-theiss-dashboard-read-and-filter-baseline.md | routed to DAI-01 (OBJ-008): it is the read baseline 369/370 measure against | tech-lead |
| .ai/research/247-worktree-development-validation.md | routed to the worktree toolchain (253, 285, 286); retained as its validation record | maintainer |
| .ai/research/249-polars-2-2-0-adoption.md | retained: M05 is accepted, and this report is the adoption evidence behind that archive row | maintainer |
| .ai/research/254-257-worktree-hardening-report.md | retained: the four-id bundle's hardening evidence; the tasks that consumed it are closed | maintainer |
| .ai/research/configuration/211-backend-policy-audit.md | retained: the backend configuration inventory the catalog generator reads | maintainer |
| .ai/research/configuration/212-frontend-policy-audit.md | retained: the frontend configuration inventory the catalog generator reads | maintainer |
| .ai/research/configuration/213-deployment-policy-audit.md | retained: the deployment configuration inventory the catalog generator reads | maintainer |
| .ai/research/dashboard-filter-interaction-performance.md | routed to DAI-01 (OBJ-008): the filter-interaction baseline | tech-lead |
| .ai/research/planning-workflow-review-2026-12-11.md | routed to OBJ-001: the independent review that asked for this milestone | tech-lead |

## 9. Receipts

| Measure | Value |
| --- | --- |
| blocks read | 0 |
| entries read | 0 |
| retired ids | none |
| 397-shaped fixture accepted by the reader | yes |

The live archive carries no dependency receipt yet. This task does not
append one: `397`'s `accept-apply` is the only writer of the acceptance
append. The reader accepts a fixture block written in that shape, which
`tests/test_planning_migrate.py` proves.

## 10. Warnings after the cutover

Every remaining warning is enumerable and owned. A class with no finding is
absent. `done-status` and `closure-state` are not promoted: the records the
migration could not prove are still live findings there, and each names the
`maintainer` who owns the undecided record. No value was rewritten to make
one pass.

| Class | Findings | Owner |
| --- | --- | --- |
| closure-state | 6 | maintainer |
| dependency | 7 | maintainer |
| done-status | 2 | maintainer |
| frontmatter | 8 | 394 (declared baseline) |
| milestone-continuation | 2 | milestone owner |
| schema-missing-field | 3 | maintainer |
| task-status | 1 | maintainer |

## 11. Idempotency and rollback

- **Rerun:** no write, byte-identical
- **Rollback revision:** `fc01ec465542f0f03345868d76b1b741e954ade4`
- **Rollback command:** `uv run --no-sync python .ai/tools/roadmap.py migrate --rollback fc01ec46`
- **What it restores:** every path in the block above, to the digest
  recorded as `before`, provided it still holds the recorded `after`.

## 12. Warning inventory detail

| Level | Class | Detail |
| --- | --- | --- |
| WARN | dependency | 028 prerequisite '098' is neither a task in either queue nor a retired id with an archive receipt; owner 'maintainer' must resolve the reference as a durable receipt, repair it with its reason, or record the missing prerequisite as a visible blocker |
| WARN | dependency | 106 prerequisite '105' is neither a task in either queue nor a retired id with an archive receipt; owner 'maintainer' must resolve the reference as a durable receipt, repair it with its reason, or record the missing prerequisite as a visible blocker |
| WARN | dependency | 154 prerequisite '153' is neither a task in either queue nor a retired id with an archive receipt; owner 'maintainer' must resolve the reference as a durable receipt, repair it with its reason, or record the missing prerequisite as a visible blocker |
| WARN | dependency | 187 prerequisite '186' is neither a task in either queue nor a retired id with an archive receipt; owner 'maintainer' must resolve the reference as a durable receipt, repair it with its reason, or record the missing prerequisite as a visible blocker |
| WARN | dependency | 210 prerequisite '234' is neither a task in either queue nor a retired id with an archive receipt; owner 'maintainer' must resolve the reference as a durable receipt, repair it with its reason, or record the missing prerequisite as a visible blocker |
| WARN | dependency | 216 prerequisite '214' is neither a task in either queue nor a retired id with an archive receipt; owner 'maintainer' must resolve the reference as a durable receipt, repair it with its reason, or record the missing prerequisite as a visible blocker |
| WARN | dependency | 216 prerequisite '215' is neither a task in either queue nor a retired id with an archive receipt; owner 'maintainer' must resolve the reference as a durable receipt, repair it with its reason, or record the missing prerequisite as a visible blocker |
| WARN | milestone-continuation | IA-01 is in-progress with no open task, so nothing distinguishes acceptance from abandonment; owner 'tech-lead' must accept the milestone or record the next stage |
| WARN | milestone-continuation | PA-ING-05 is in-progress with no open task, so nothing distinguishes acceptance from abandonment; owner 'implementor' must accept the milestone or record the next stage |
| WARN | closure-state | .ai/tasks/done/028-apply-approved-import-bounds_DONE.yaml carries a terminal status but no closure block (owner maintainer) |
| WARN | closure-state | .ai/tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml carries a terminal status but no closure block (owner maintainer) |
| WARN | closure-state | .ai/tasks/done/154-apply-approved-b07-query-capacity_DONE.yaml carries a terminal status but no closure block (owner maintainer) |
| WARN | done-status | .ai/tasks/done/187-verify-ingestion-fast-paths-adoption_DONE.yaml sits in the done queue with status 'pending' (owner maintainer) |
| WARN | closure-state | .ai/tasks/done/208-add-repeatable-dependency-and-image-scans_DONE.yaml carries a terminal status but no closure block (owner maintainer) |
| WARN | done-status | .ai/tasks/done/251-add-read-only-dependency-maintenance-workflow_DONE.yaml sits in the done queue with status 'pending' (owner maintainer) |
| WARN | closure-state | .ai/tasks/done/321-design-mergeable-generic-aggregate-states_DONE.yaml is a research task without research_verdict (owner maintainer) |
| WARN | closure-state | .ai/tasks/done/357-benchmark-theiss-old-and-new-inputs_DONE.yaml is a research task without research_verdict (owner maintainer) |
| WARN | frontmatter | docs/07-frontend/architecture.md has related entry 'pages', which names neither a document id nor a path - declared baseline, owner 394 |
| WARN | frontmatter | docs/07-frontend/architecture.md has related entry 'auth-flow', which names neither a document id nor a path - declared baseline, owner 394 |
| WARN | frontmatter | docs/07-frontend/auth-flow.md has related entry 'pages', which names neither a document id nor a path - declared baseline, owner 394 |
| WARN | frontmatter | docs/07-frontend/frontend-security.md has related entry 'auth-flow', which names neither a document id nor a path - declared baseline, owner 394 |
| WARN | frontmatter | docs/07-frontend/fsd-structure.md has related entry 'pages', which names neither a document id nor a path - declared baseline, owner 394 |
| WARN | frontmatter | docs/07-frontend/fsd-structure.md has related entry 'auth-flow', which names neither a document id nor a path - declared baseline, owner 394 |
| WARN | frontmatter | docs/07-frontend/pages.md has related entry 'auth-flow', which names neither a document id nor a path - declared baseline, owner 394 |
| WARN | frontmatter | docs/07-frontend/upload-ui.md has related entry 'pages', which names neither a document id nor a path - declared baseline, owner 394 |
| WARN | schema-missing-field | .ai/tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml: required field 'type' is absent (promotion owner maintainer) |
| WARN | schema-missing-field | .ai/tasks/done/154-apply-approved-b07-query-capacity_DONE.yaml: required field 'type' is absent (promotion owner maintainer) |
| WARN | schema-missing-field | .ai/tasks/done/291-keep-integer-and-float-dimension-categories-distinct_DONE.yaml: required field 'priority' is absent (promotion owner maintainer) |
| WARN | task-status | .ai/tasks/todo/216-verify-theiss-dashboard-read-and-filter-changes.yaml: status 'in_progress' is outside the vocabulary; write 'in-progress' (promotion owner maintainer) |
