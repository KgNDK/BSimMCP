"""A small IFC4 building made with IfcOpenShell for the tests: one storey, two offices, external
walls with a layer set and U-value, a south window, a door and a roof slab. Office 1.01 has base
quantities; office 1.02 only geometry, so its values must come from the shape."""

from __future__ import annotations

from pathlib import Path

import numpy as np


def make_ifc(path: Path, true_north: tuple[float, float] | None = None) -> Path:
    import ifcopenshell
    import ifcopenshell.api as api
    import ifcopenshell.api.aggregate, ifcopenshell.api.context, ifcopenshell.api.geometry  # noqa: E401
    import ifcopenshell.api.material, ifcopenshell.api.project, ifcopenshell.api.pset  # noqa: E401
    import ifcopenshell.api.root, ifcopenshell.api.spatial, ifcopenshell.api.type, ifcopenshell.api.unit  # noqa: E401
    from ifcopenshell.util.shape_builder import ShapeBuilder

    f = api.project.create_file(version="IFC4")
    project = api.root.create_entity(f, ifc_class="IfcProject", name="Testhus")
    api.unit.assign_unit(f, length={"is_metric": True, "raw": "METERS"})  # metres, m², m³
    ctx = api.context.add_context(f, context_type="Model")
    body = api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW",
                                   parent=ctx)
    if true_north:
        ctx.TrueNorth = f.createIfcDirection(list(true_north))
    site = api.root.create_entity(f, ifc_class="IfcSite", name="Grund")
    building = api.root.create_entity(f, ifc_class="IfcBuilding", name="Hus")
    storey = api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="Stueetage")
    storey.Elevation = 0.0
    api.aggregate.assign_object(f, products=[site], relating_object=project)
    api.aggregate.assign_object(f, products=[building], relating_object=site)
    api.aggregate.assign_object(f, products=[storey], relating_object=building)
    sb = ShapeBuilder(f)

    def box(el, x, y, z, dx, dy, dz):
        rep = sb.get_representation(body, [sb.extrude(sb.rectangle(size=np.array([dx, dy])), magnitude=dz)])
        api.geometry.assign_representation(f, product=el, representation=rep)
        m = np.eye(4)
        m[:3, 3] = [x, y, z]
        api.geometry.edit_object_placement(f, product=el, matrix=m, is_si=True)

    def contain(el):
        api.spatial.assign_container(f, products=[el], relating_structure=storey)

    # two offices side by side, 5 x 4 m and 3 x 4 m, 2.8 m high (y = north)
    for name, long, x, dx, qto in (("1.01", "Kontor", 0.0, 5.0, True), ("1.02", "Mødelokale", 5.0, 3.0, False)):
        sp = api.root.create_entity(f, ifc_class="IfcSpace", name=name)
        sp.LongName = long
        api.aggregate.assign_object(f, products=[sp], relating_object=storey)
        box(sp, x, 0, 0, dx, 4, 2.8)
        if qto:
            q = api.pset.add_qto(f, product=sp, name="Qto_SpaceBaseQuantities")
            api.pset.edit_qto(f, qto=q, properties={"NetFloorArea": 20.0, "NetVolume": 56.0, "Height": 2.8})
        ps = api.pset.add_pset(f, product=sp, name="Pset_SpaceCommon")
        api.pset.edit_pset(f, pset=ps, properties={"OccupancyType": "kontor" if qto else "mødelokale"})

    # external wall type with a layer set and U-value
    wtype = api.root.create_entity(f, ifc_class="IfcWallType", name="Ydervæg 400")
    lset = api.material.add_material_set(f, name="Ydervæg 400", set_type="IfcMaterialLayerSet")
    for mat, t in (("Tegl", 0.108), ("Mineraluld", 0.19), ("Beton", 0.1)):
        layer = api.material.add_layer(f, layer_set=lset, material=api.material.add_material(f, name=mat))
        api.material.edit_layer(f, layer=layer, attributes={"LayerThickness": t})
    api.material.assign_material(f, products=[wtype], material=lset)
    wall = api.root.create_entity(f, ifc_class="IfcWall", name="Sydfacade")
    api.type.assign_type(f, related_objects=[wall], relating_type=wtype)
    box(wall, 0, -0.4, 0, 8, 0.4, 2.8)
    contain(wall)
    ps = api.pset.add_pset(f, product=wall, name="Pset_WallCommon")
    api.pset.edit_pset(f, pset=ps, properties={"IsExternal": True, "ThermalTransmittance": 0.15})
    q = api.pset.add_qto(f, product=wall, name="Qto_WallBaseQuantities")
    api.pset.edit_qto(f, qto=q, properties={"NetSideArea": 20.6})

    # a south window (in the south wall) and a door to the north
    win = api.root.create_entity(f, ifc_class="IfcWindow", name="V1")
    win.OverallWidth, win.OverallHeight = 1.5, 1.2
    box(win, 1.0, -0.3, 0.9, 1.5, 0.1, 1.2)
    contain(win)
    ps = api.pset.add_pset(f, product=win, name="Pset_WindowCommon")
    api.pset.edit_pset(f, pset=ps, properties={"IsExternal": True, "ThermalTransmittance": 0.8,
                                                "SolarHeatGainTransmittance": 0.5})
    door = api.root.create_entity(f, ifc_class="IfcDoor", name="D1")
    door.OverallWidth, door.OverallHeight = 1.0, 2.1
    box(door, 6.0, 4.0, 0, 1.0, 0.1, 2.1)
    contain(door)
    ps = api.pset.add_pset(f, product=door, name="Pset_DoorCommon")
    api.pset.edit_pset(f, pset=ps, properties={"IsExternal": True, "ThermalTransmittance": 1.2})

    roof = api.root.create_entity(f, ifc_class="IfcSlab", name="Tag", predefined_type="ROOF")
    box(roof, 0, 0, 2.8, 8, 4, 0.3)
    contain(roof)
    ps = api.pset.add_pset(f, product=roof, name="Pset_SlabCommon")
    api.pset.edit_pset(f, pset=ps, properties={"IsExternal": True, "ThermalTransmittance": 0.1})

    f.write(str(path))
    return path
