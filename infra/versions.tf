terraform {
  required_version = ">= 1.15"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 5.100.0"
    }
  }

  # The state bucket is created by infra/bootstrap at human step H4, so `init`
  # here uses -backend=false until then.
  backend "s3" {
    bucket       = "jazzdos-fire-exposure-tfstate"
    key          = "fire-exposure/terraform.tfstate"
    region       = "ap-southeast-2"
    profile      = "fire-exposure-tf"
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region  = "ap-southeast-2"
  profile = "fire-exposure-tf"
}
