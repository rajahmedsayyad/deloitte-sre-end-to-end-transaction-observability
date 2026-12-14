# Phase 7A — Pre-Rebalance Baseline

- **Timestamp (UTC):** `2026-12-14T19:01:07.325647+00:00`
- **Prometheus Targets:** `{"correlator": ["up"], "envoy-l7": ["up"], "haproxy-l4": ["up"], "kube-state-metrics": ["up"], "kubernetes-cadvisor": ["up", "up"], "node-exporter": ["up", "up"], "otel-collector": ["up"], "otel-spanmetrics": ["up"], "prometheus": ["up"], "synthetic-firewall": ["up"], "synthetic-router": ["up"], "tomcat-app": ["up", "up"]}`
- **Active Alerts:** `[]`

## Nodes
```text
NAME         STATUS   ROLES           AGE   VERSION        INTERNAL-IP     EXTERNAL-IP   OS-IMAGE             KERNEL-VERSION           CONTAINER-RUNTIME
k3s-agent    Ready    <none>          54m   v1.37.3+k3s1   172.31.1.25     <none>        Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
k3s-server   Ready    control-plane   62m   v1.37.3+k3s1   172.31.39.230   <none>        Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
```

## Workloads, Services, Endpoints & PVCs
```text
NAME                                 READY   UP-TO-DATE   AVAILABLE   AGE   CONTAINERS                        IMAGES                                                              SELECTOR
deployment.apps/correlator           1/1     1            1           48m   correlator                        python:3.12.5-alpine                                                app=correlator
deployment.apps/envoy-l7             1/1     1            1           48m   envoy,envoy-log-shipper           envoyproxy/envoy:v1.31.2,python:3.12.5-alpine                       app=envoy-l7
deployment.apps/grafana              1/1     1            1           48m   grafana                           grafana/grafana:11.1.0                                              app=grafana
deployment.apps/haproxy-l4           1/1     1            1           48m   haproxy                           haproxy:2.9.9-alpine                                                app=haproxy-l4
deployment.apps/kube-state-metrics   1/1     1            1           48m   kube-state-metrics                registry.k8s.io/kube-state-metrics/kube-state-metrics:v2.13.0       app=kube-state-metrics
deployment.apps/otel-collector       1/1     1            1           48m   otel-collector,otel-log-shipper   otel/opentelemetry-collector-contrib:0.111.0,python:3.12.5-alpine   app=otel-collector
deployment.apps/prometheus           1/1     1            1           48m   prometheus                        prom/prometheus:v2.53.0                                             app=prometheus
deployment.apps/synthetic-firewall   1/1     1            1           48m   firewall,fw-log-shipper           python:3.12.5-alpine,python:3.12.5-alpine                           app=synthetic-firewall
deployment.apps/synthetic-router     1/1     1            1           48m   router,router-log-shipper         python:3.12.5-alpine,python:3.12.5-alpine                           app=synthetic-router
deployment.apps/tomcat-app           2/2     2            2           48m   tomcat-app,tomcat-log-shipper     docker.io/library/deloitte-obs-tomcat:phase2,python:3.12.5-alpine   app=tomcat-app

NAME                                      READY   STATUS    RESTARTS   AGE     IP           NODE         NOMINATED NODE   READINESS GATES
pod/correlator-7c86cf6cdf-246vk           1/1     Running   0          29m     10.42.0.14   k3s-server   <none>           <none>
pod/envoy-l7-64cd4c595b-zzglv             2/2     Running   0          29m     10.42.0.16   k3s-server   <none>           <none>
pod/grafana-759f8df658-8m4mg              1/1     Running   0          29m     10.42.1.11   k3s-agent    <none>           <none>
pod/haproxy-l4-869c5977c8-btmpd           1/1     Running   0          48m     10.42.0.7    k3s-server   <none>           <none>
pod/kube-state-metrics-7d858fd65c-dq75n   1/1     Running   0          29m     10.42.0.15   k3s-server   <none>           <none>
pod/node-exporter-qcct5                   1/1     Running   0          48m     10.42.0.10   k3s-server   <none>           <none>
pod/node-exporter-vhzcp                   1/1     Running   0          48m     10.42.1.9    k3s-agent    <none>           <none>
pod/otel-collector-69657b5cf4-4lxjl       2/2     Running   0          29m     10.42.0.13   k3s-server   <none>           <none>
pod/prometheus-54cf95b55d-7g8nk           1/1     Running   0          48m     10.42.0.11   k3s-server   <none>           <none>
pod/synthetic-firewall-7ff78ccf4b-cth9x   2/2     Running   0          29m     10.42.0.12   k3s-server   <none>           <none>
pod/synthetic-router-699867f44b-bxksz     2/2     Running   0          48m     10.42.0.8    k3s-server   <none>           <none>
pod/tomcat-app-bf89cf45d-l24g9            2/2     Running   0          2m27s   10.42.1.12   k3s-agent    <none>           <none>
pod/tomcat-app-bf89cf45d-m5xs7            2/2     Running   0          2m6s    10.42.1.13   k3s-agent    <none>           <none>

NAME                         TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)                               AGE   SELECTOR
service/correlator           ClusterIP   10.43.200.20    <none>        9105/TCP,5514/UDP                     48m   app=correlator
service/envoy-l7             ClusterIP   10.43.11.70     <none>        8080/TCP,9901/TCP                     48m   app=envoy-l7
service/grafana              ClusterIP   10.43.158.176   <none>        3000/TCP                              48m   app=grafana
service/haproxy-l4           ClusterIP   10.43.165.154   <none>        18080/TCP,8404/TCP                    48m   app=haproxy-l4
service/kube-state-metrics   ClusterIP   10.43.174.81    <none>        8080/TCP                              48m   app=kube-state-metrics
service/otel-collector       ClusterIP   10.43.209.86    <none>        4317/TCP,4318/TCP,8888/TCP,8889/TCP   48m   app=otel-collector
service/prometheus           ClusterIP   10.43.204.38    <none>        9090/TCP                              48m   app=prometheus
service/synthetic-firewall   ClusterIP   10.43.22.199    <none>        18080/TCP,9102/TCP                    48m   app=synthetic-firewall
service/synthetic-router     ClusterIP   10.43.4.61      <none>        18080/TCP,9101/TCP                    48m   app=synthetic-router
service/tomcat-app           ClusterIP   None            <none>        8080/TCP                              48m   app=tomcat-app

NAME                           ENDPOINTS                                                     AGE
endpoints/correlator           10.42.0.14:5514,10.42.0.14:9105                               48m
endpoints/envoy-l7             10.42.0.16:9901,10.42.0.16:8080                               48m
endpoints/grafana              10.42.1.11:3000                                               48m
endpoints/haproxy-l4           10.42.0.7:8404,10.42.0.7:18080                                48m
endpoints/kube-state-metrics   10.42.0.15:8080                                               48m
endpoints/otel-collector       10.42.0.13:8889,10.42.0.13:4318,10.42.0.13:8888 + 1 more...   48m
endpoints/prometheus           10.42.0.11:9090                                               48m
endpoints/synthetic-firewall   10.42.0.12:18080,10.42.0.12:9102                              48m
endpoints/synthetic-router     10.42.0.8:9101,10.42.0.8:18080                                48m
endpoints/tomcat-app           10.42.1.12:8080,10.42.1.13:8080                               48m

NAME                                   STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   VOLUMEATTRIBUTESCLASS   AGE   VOLUMEMODE
persistentvolumeclaim/grafana-pvc      Bound    pvc-5ebb8de2-89d7-40dc-97b7-f9041eef8b4d   1Gi        RWO            local-path     <unset>                 48m   Filesystem
persistentvolumeclaim/prometheus-pvc   Bound    pvc-087eaf3d-9b78-46cf-b79b-786fb8584d90   2Gi        RWO            local-path     <unset>                 48m   Filesystem
```
