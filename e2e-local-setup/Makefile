SHELL := /bin/bash
.DEFAULT_GOAL := help

MINIKUBE_DRIVER ?= docker
MINIKUBE_PROFILE ?= minikube
ARGOCD_NAMESPACE ?= argocd
CNPG_NAMESPACE ?= cnpg-system
ARGOCD_MANIFEST_URL ?= https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
SETUP_TIMEOUT ?= 600s
SETUP_STEPS := check-tools minikube namespaces argocd argocd-wait apps apps-wait deploy status
PROVIDER_APPS ?= cloudnative-pg argo-workflows

.PHONY: help check-tools setup setup-from minikube namespaces argocd argocd-wait argocd-password argocd-port-forward apps apps-wait cloudnative-pg deploy status

help:
	@echo "Local setup automation targets"
	@echo ""
	@echo "Usage: make <target>"
	@echo ""
	@echo "Targets:"
	@echo "  setup               Full local setup (minikube + argo cd + manifests)"
	@echo "  setup-from          Resume setup from a step, e.g. make setup-from START_AT=argocd"
	@echo "  check-tools         Verify required CLIs are installed"
	@echo "  minikube            Start minikube and enable local registry addon"
	@echo "  namespaces          Create argocd and cnpg namespaces (idempotent)"
	@echo "  argocd              Install Argo CD and patch argocd-server service"
	@echo "  argocd-wait         Wait for Argo CD pods/deployments to become ready"
	@echo "  argocd-password     Print Argo CD initial admin password"
	@echo "  argocd-port-forward Port-forward Argo CD UI on https://localhost:8080"
	@echo "  apps                Apply all manifests from apps folder"
	@echo "  apps-wait           Wait for provider Applications to be Synced and Healthy"
	@echo "  cloudnative-pg      Backward-compatible alias for 'apps'"
	@echo "  deploy              Apply local kustomize manifests from current directory"
	@echo "  status              Print cluster and pod status"
	@echo ""
	@echo "Variables: MINIKUBE_DRIVER=$(MINIKUBE_DRIVER), MINIKUBE_PROFILE=$(MINIKUBE_PROFILE), SETUP_TIMEOUT=$(SETUP_TIMEOUT), PROVIDER_APPS='$(PROVIDER_APPS)'"

check-tools:
	@command -v kubectl >/dev/null || { echo "kubectl is required"; exit 1; }
	@command -v minikube >/dev/null || { echo "minikube is required"; exit 1; }
	@echo "Required tools found: kubectl, minikube"

setup: check-tools minikube namespaces argocd argocd-wait apps apps-wait deploy status
	@echo "Setup complete."
	@echo "Run 'make argocd-password' to get admin password."
	@echo "Run 'make argocd-port-forward' to open Argo CD locally."

setup-from:
	@if [[ -z "$(START_AT)" ]]; then \
		echo "Usage: make setup-from START_AT=<step>"; \
		echo "Valid steps: $(SETUP_STEPS)"; \
		exit 1; \
	fi
	@steps=( $(SETUP_STEPS) ); \
	found=0; \
	run_steps=""; \
	for step in "$${steps[@]}"; do \
		if [[ "$$step" == "$(START_AT)" ]]; then found=1; fi; \
		if [[ $$found -eq 1 ]]; then run_steps="$$run_steps $$step"; fi; \
	done; \
	if [[ $$found -eq 0 ]]; then \
		echo "Invalid START_AT='$(START_AT)'"; \
		echo "Valid steps: $(SETUP_STEPS)"; \
		exit 1; \
	fi; \
	echo "Running setup from '$(START_AT)':$$run_steps"; \
	$(MAKE) $$run_steps

minikube:
	@echo "Starting minikube (profile=$(MINIKUBE_PROFILE), driver=$(MINIKUBE_DRIVER))..."
	@minikube start --profile="$(MINIKUBE_PROFILE)" --driver="$(MINIKUBE_DRIVER)"
	@echo "Enabling minikube registry addon..."
	@minikube -p "$(MINIKUBE_PROFILE)" addons enable registry

namespaces:
	@kubectl get ns "$(ARGOCD_NAMESPACE)" >/dev/null 2>&1 || kubectl create namespace "$(ARGOCD_NAMESPACE)"
	@kubectl get ns "$(CNPG_NAMESPACE)" >/dev/null 2>&1 || kubectl create namespace "$(CNPG_NAMESPACE)"

argocd:
	@echo "Installing Argo CD..."
	@kubectl apply --server-side -n "$(ARGOCD_NAMESPACE)" -f "$(ARGOCD_MANIFEST_URL)"
	@echo "Patching Argo CD server service to LoadBalancer..."
	@kubectl patch svc argocd-server -n "$(ARGOCD_NAMESPACE)" -p '{"spec": {"type": "LoadBalancer"}}'

argocd-wait:
	@echo "Waiting for Argo CD deployments to become available..."
	@kubectl wait --for=condition=Available deployment --all -n "$(ARGOCD_NAMESPACE)" --timeout="$(SETUP_TIMEOUT)"
	@echo "Waiting for Argo CD pods to become ready..."
	@kubectl wait --for=condition=Ready pod --all -n "$(ARGOCD_NAMESPACE)" --timeout="$(SETUP_TIMEOUT)"

argocd-password:
	@argocd admin initial-password -n "$(ARGOCD_NAMESPACE)"

argocd-port-forward:
	@echo "Argo CD UI available at https://localhost:8080"
	@kubectl port-forward svc/argocd-server -n "$(ARGOCD_NAMESPACE)" 8080:443

apps:
	@kubectl apply -f apps/

apps-wait:
	@echo "Waiting for provider Applications to be Synced and Healthy..."
	@for app in $(PROVIDER_APPS); do \
		echo "Waiting for $$app sync status..."; \
		kubectl wait --for=jsonpath='{.status.sync.status}'=Synced application/$$app -n "$(ARGOCD_NAMESPACE)" --timeout="$(SETUP_TIMEOUT)"; \
		echo "Waiting for $$app health status..."; \
		kubectl wait --for=jsonpath='{.status.health.status}'=Healthy application/$$app -n "$(ARGOCD_NAMESPACE)" --timeout="$(SETUP_TIMEOUT)"; \
	done

cloudnative-pg: apps

deploy:
	@kubectl apply -k .

status:
	@echo "Current context:"
	@kubectl config current-context
	@echo ""
	@echo "Argo CD pods:"
	@kubectl get pods -n "$(ARGOCD_NAMESPACE)"
	@echo ""
	@echo "Default namespace pods:"
	@kubectl get pods -n default