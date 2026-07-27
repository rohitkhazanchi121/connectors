# Local Kubernetes & Argo CD Setup Guide

## Prerequisites Check
* Disable VPN to install all the required libraries.

## Quick Start (Automated)
Run setup from the repository root using the new Makefile.

```bash
make setup
```

Useful follow-up targets:

```bash
make argocd-password
make argocd-port-forward
make status
```

## RUN Makefile from a particular step
e.g
```bash
# From argocd onward:
make setup-from START_AT=argocd
# From deploy onward:
make setup-from START_AT=deploy
#Full run as before:
make setup
```



### Verify kubectl Installation
```bash
kubectl version --client
```
Install kubectl (macOS):
```bash
brew install kubectl
```

### Minikube Setup
Install Minikube (macOS):
```bash
brew install minikube
```
Verify Minikube Installation:
```bash
minikube version
```
Start Minikube with Docker Driver:
```bash
minikube start --driver=docker
```
Enable Local Registry Addon:
```bash
minikube addons enable registry
```
After running `minikube start`, it configures your kubeconfig file at `~/.kube/config`, and `kubectl` points to the Minikube cluster.

### Verifying Minikube Cluster
Check Current Context:
```bash
kubectl config current-context
```
Should return: `minikube`

List All Contexts:
```bash
kubectl config get-contexts
```

## Install Argo CD on Minikube

### Create Namespace for Argo CD
```bash
kubectl create namespace argocd
kubectl create namespace cnpg-system
```

### Install Argo CD
```bash
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
```

### Install Argo CD CLI
```bash
brew install argocd
```

### Check Argo CD Pod Status
```bash
kubectl get pods -n argocd
```
Wait until all pods are in the `Running` state.

### Access Argo CD UI
Patch Argo CD Server to LoadBalancer:
```bash
kubectl patch svc argocd-server -n argocd -p '{"spec": {"type": "LoadBalancer"}}'
```

### Argo CD Login
Retrieve Initial Admin Password:
```bash
argocd admin initial-password -n argocd
```

Optional: Port Forwarding:
```bash
kubectl port-forward svc/argocd-server -n argocd 8080:443
```
Access via: `https://localhost:8080`


Login to Argo CD CLI:
```bash
argocd login localhost:8080
```
- Username: `admin`
- Password: (from previous command)

### Verify all services are running for ARGOCD
```bash
kubectl kubectl get pods -n argocd
```
![alt text](image.png)

### Apply Cloudnative PG Operator
```bash
kubectl apply -f e2e-local-setup/apps/cloudnative-pg.yaml
```

## Deploy Jobs and Postgres database Locally (No GitOps)
Use Kustomize as the local trigger to deploy all jobs and supporting manifests from this repository checkout.
```bash
kubectl apply -k e2e-local-setup
```

### Connect to Postgres deployed to minikube
#### Port forward the postgres service to your local port
##### List all the postgres services
```bash
kubectl get svc -n default  
``` 
![alt text](image-1.png)

Port Forward
```bash
kubectl -n default port-forward svc/timescale-postgres-rw 5432:5432
```

#### Username and password
Secret are set in jobs/database.yaml file
```bash
UserName:
kubectl get secret app-user-secret \
  -o jsonpath="{.data.username}" | base64 -d

Password:
kubectl get secret app-user-secret \
  -o jsonpath="{.data.password}" | base64 -d
```

### Check if Timescaledb extension exists, if not create the extension manually
```bash
select * from pg_extension 

CREATE EXTENSION IF NOT EXISTS timescaledb
```


## All the steps above have created the enviornment, we need to now built the docker images and push it to minikube registry

### Use Minikube Docker Daemon to build your docker images
```bash
eval $(minikube docker-env)
```
is used to configure your shell to use the Docker daemon inside the Minikube VM, instead of your local machine's Docker daemon.
Kubernetes inside Minikube will look for images in Minikube’s Docker daemon, not your host's.
This avoids needing to push your image to a remote registry — it's available directly to Minikube.

### Check Docker Info
```bash
docker info
```
## Build and Push Docker Image Docker daemon inside the Minikube VM and push to minikube local registry
```bash
eval $(minikube docker-env)
docker build -t localhost:5000/my-image:tag .
docker push localhost:5000/my-image:tag
# shortcut for all:
docker images --format '{{.Repository}}:{{.Tag}}' | grep -i localhost:5000 | xargs  -r -I {} docker push {}
```

Build docker image using the GitRepo of the application or can be downloaded from ACR.

localhost:5000 is must in the docker image name, image name and tag you can specify whatever is needed and updated the corresponding manifest file.
e.g. 
1. materilizer image name in manifest is `localhost:5000/materializer:tag`
![alt text](image-2.png)
2. datastore in manifest is `localhost:5000/datastore:tag`


Minikube's local registry runs on `localhost:5000`.


### JOB Trigger and Status

List all the Pods currently running on minikube with status
```bash
kubectl pods -n default
```

Logs of the pod (replace pod name)
```bash
kubectl logs -n default <pod-name>
```

List Cron jobs
```bash
kubectl get cronjobs -n default
```

Create job from a cronjob
```bash
kubectl create job --from=cronjob/<cron-job-name> <jobname> -n default
```
< cron-job-name >: is the cron name from the list using the List cron job command.

< jobname >: name you want to give to the create job from cronjob

Logs of the job
```bash
kubectl logs -n default <jobname>
```

If your job has InitContainer, you can get the status of the init container in the jobs
```bash
kubectl logs -n default <jobname> -c <initContainerName> 
```

Use `-f` parameter to logs command to continously stream logs of the job
```bash
kubectl logs -n default <jobname> -f
```

### Manifest for all the application defined under `e2e-local-setup/jobs`

If you want to update the environment variable for the application update using the corresponding manifest.

If a new application is needed, add its corresponding manifest and update `kustomization.yaml` and apply again `kubectl apply -k e2e-local-setup`


## GET URI for presentation/UI (accessible from local machine)
minikube service pro-opti-ui --url
