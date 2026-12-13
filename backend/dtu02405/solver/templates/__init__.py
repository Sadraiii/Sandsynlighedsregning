"""Method templates, one module per problem type. Add a module and list it in ``ALL``."""
from __future__ import annotations

from ..model import MethodTemplate
from . import (
    conditional_multiplication,
    events_complement_union,
    conditional_total_probability,
    conditional_bayes,
    events_independent_product,
    repeated_binomial,
    repeated_hypergeometric,
    counting_equally_likely,
    repeated_normal_approx_binomial,
    dist_poisson,
    dist_geometric,
    dist_exponential,
    dist_normal_standardise,
    dist_uniform,
    moments_linearity,
    dist_clt_sum,
    moments_discrete_table,
    transform_change_of_variable,
    dist_cdf_method,
    transform_min_max,
    dist_gamma_poisson_process,
    joint_density_region,
    joint_covariance,
    joint_conditional_expectation,
    joint_bivariate_normal,
)

ALL: tuple[MethodTemplate, ...] = (
    conditional_multiplication.TEMPLATE,
    events_complement_union.TEMPLATE,
    conditional_total_probability.TEMPLATE,
    conditional_bayes.TEMPLATE,
    events_independent_product.TEMPLATE,
    repeated_binomial.TEMPLATE,
    repeated_hypergeometric.TEMPLATE,
    counting_equally_likely.TEMPLATE,
    repeated_normal_approx_binomial.TEMPLATE,
    dist_poisson.TEMPLATE,
    dist_geometric.TEMPLATE,
    dist_exponential.TEMPLATE,
    dist_normal_standardise.TEMPLATE,
    dist_uniform.TEMPLATE,
    moments_linearity.TEMPLATE,
    dist_clt_sum.TEMPLATE,
    moments_discrete_table.TEMPLATE,
    transform_change_of_variable.TEMPLATE,
    dist_cdf_method.TEMPLATE,
    transform_min_max.TEMPLATE,
    dist_gamma_poisson_process.TEMPLATE,
    joint_density_region.TEMPLATE,
    joint_covariance.TEMPLATE,
    joint_conditional_expectation.TEMPLATE,
    joint_bivariate_normal.TEMPLATE,
)

BY_ID: dict[str, MethodTemplate] = {t.id: t for t in ALL}
assert len(BY_ID) == len(ALL), "duplicate template id"
