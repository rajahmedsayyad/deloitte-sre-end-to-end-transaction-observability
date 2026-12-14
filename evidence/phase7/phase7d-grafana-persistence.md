# Phase 7D — Grafana PVC Persistence Audit

- **Timestamp (UTC):** `2026-12-14T19:11:32.837868+00:00`
- **Decision:** Preserved existing `grafana-pvc` (`local-path`, `1Gi`, `ReadWriteOnce`, bound to `k3s-agent`) and updated `grafana` + `prometheus` Deployments to `strategy: type: Recreate` so single-writer RWO lock contention cannot happen during rolling updates.
- **Why No PVC Migration Was Executed:** Re-provisioning to RWX (`EFS`/NFS) would require paid AWS infrastructure (disallowed) or risky live PVC deletion; dashboards and datasources are already declaratively provisioned via ConfigMaps (`grafana-dashboards`, `grafana-k3s-provisioning`) and backed into `grafana.db`.

## Live Inspection
```text
Name:          grafana-pvc
Namespace:     deloitte-tx-obs
StorageClass:  local-path
Status:        Bound
Volume:        pvc-5ebb8de2-89d7-40dc-97b7-f9041eef8b4d
Labels:        <none>
Annotations:   pv.kubernetes.io/bind-completed: yes
               pv.kubernetes.io/bound-by-controller: yes
               volume.beta.kubernetes.io/storage-provisioner: rancher.io/local-path
               volume.kubernetes.io/selected-node: k3s-agent
               volume.kubernetes.io/storage-provisioner: rancher.io/local-path
Finalizers:    [kubernetes.io/pvc-protection]
Capacity:      1Gi
Access Modes:  RWO
VolumeMode:    Filesystem
Used By:       grafana-759f8df658-8m4mg
Conditions:
  Type     Status  LastProbeTime                     LastTransitionTime                Reason        Message
  ----     ------  -----------------                 ------------------                ------        -------
  Unused   False   Mon, 01 Jan 0001 00:00:00 +0000   Mon, 14 Dec 2026 18:12:58 +0000   PodUsingPVC   A pod is currently referencing this PVC
Events:
  Type    Reason                 Age                From                                                                                                Message
  ----    ------                 ----               ----                                                                                                -------
  Normal  WaitForFirstConsumer   58m (x2 over 58m)  persistentvolume-controller                                                                         waiting for first consumer to be created before binding
  Normal  Provisioning           58m                rancher.io/local-path_local-path-provisioner-56c6584955-nl9g7_500e2686-3710-4daf-b156-fc05e0a02dec  External provisioner is provisioning volume for claim "deloitte-tx-obs/grafana-pvc"
  Normal  ExternalProvisioning   58m (x3 over 58m)  persistentvolume-controller                                                                         Waiting for a volume to be created either by the external provisioner 'rancher.io/local-path' or manually by the system administrator. If volume creation is delayed, please verify that the provisioner is running and correctly registered.
  Normal  ProvisioningSucceeded  58m                rancher.io/local-path_local-path-provisioner-56c6584955-nl9g7_500e2686-3710-4daf-b156-fc05e0a02dec  Successfully provisioned volume pvc-5ebb8de2-89d7-40dc-97b7-f9041eef8b4d
---
/etc/grafana/provisioning/dashboards:
total 4K     
-rw-r--r--    1 root     472          213 Dec 14 18:32 dashboards.yml

/var/lib/grafana:
total 1M     
drwx--S---    2 grafana  472         4.0K Dec 14 18:13 csv
drwxrwsrwx    3 root     472         4.0K Dec 14 18:32 dashboards
-rw-r-----    1 grafana  472      1004.0K Dec 14 19:02 grafana.db
drwx--S---    2 grafana  472         4.0K Dec 14 18:13 pdf
drwxr-sr-x    2 grafana  472         4.0K Dec 14 18:13 plugins
drwx--S---    2 grafana  472         4.0K Dec 14 18:13 png

/var/lib/grafana/dashboards:
total 0      
lrwxrwxrwx    1 root     472           37 Dec 14 18:32 k8s-cluster-observability.json -> ..data/k8s-cluster-observability.json
lrwxrwxrwx    1 root     472           37 Dec 14 18:32 tx-observability-overview.json -> ..data/tx-observability-overview.json
```
